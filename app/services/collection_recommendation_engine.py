"""
app/services/collection_recommendation_engine.py

AI Collection Recommendation Engine — deterministic, business-aware.

Public API:
    generate_collection_recommendations(customer_facts: dict) -> dict

customer_facts keys consumed:
    display_score        int  0–100  calibrated display risk score
    overdue_days         int         0 if unknown/zero
    overdue_amount       float       VND; 0 or None if unknown
    outstanding          float       VND total unpaid
    customer_type        str         "government" | "bank" | "state_owned" | "fdi" | "sme" | "enterprise"
    payment_deterioration bool | None  True = confirmed deterioration trend
    trend_severity       str         "high" | "medium" | "low" | None
    collection_history   str | None  "escalated" | "disputed" | "committed" | None
    sla_breach_days      int | None  days overdue on SLA; None = no SLA context
    overdue_status       str         "known_zero" | "estimated" | "unknown"

Returns dict:
    priority_level           "LOW" | "MEDIUM" | "HIGH" | "VERY_HIGH"
    urgency                  str  (Vietnamese short label)
    recommended_actions      list[str]
    escalation_needed        bool
    freeze_credit_recommended bool
    followup_window_hours    int
    rationale                str
    monitoring_only          bool  True when zero-debt gate activated

Zero-debt hard gate ([TRACE_COLLECTION_GATING]):
    When outstanding=0 AND overdue_days=0 AND overdue_amount=0, the engine
    immediately returns a monitoring-only response with LOW priority, no
    escalation, no freeze-credit, and only passive tracking actions.
    All aggressive collection recommendations are suppressed.
"""
import logging
from typing import Optional

logger = logging.getLogger(__name__)

# ─── priority thresholds ──────────────────────────────────────────────────────

_SCORE_VERY_HIGH = 85
_SCORE_HIGH      = 70
_SCORE_MEDIUM    = 50

_OVERDUE_CRITICAL = 90   # days
_OVERDUE_HIGH     = 30   # days
_OVERDUE_MEDIUM   = 1    # days > 0 = some overdue

_MATERIAL_AMOUNT  = 500_000_000   # 500M VND
_LARGE_AMOUNT     = 1_000_000_000  # 1B VND

# Customer types that require softer treatment unless overdue is confirmed
_SENSITIVE_TYPES = frozenset({"government", "bank", "state_owned"})


def _is_confirmed_overdue(overdue_days: int, overdue_status: str) -> bool:
    """True only when overdue is confirmed (not just estimated)."""
    return overdue_days > 0 and overdue_status in ("estimated", "known_zero")


def _is_material_overdue(overdue_amount: float, outstanding: float, overdue_days: int) -> bool:
    return (
        overdue_amount >= _MATERIAL_AMOUNT
        or (overdue_days >= _OVERDUE_CRITICAL and outstanding >= _MATERIAL_AMOUNT)
    )


def generate_collection_recommendations(customer_facts: dict) -> dict:
    """
    Deterministic collection recommendation engine.

    [TRACE_COLLECTION_RECOMMENDATION] emitted on every call.
    [TRACE_COLLECTION_PRIORITY] emitted when priority >= HIGH.

    Invariants:
    - High trend alone does NOT trigger credit freeze
    - Government/bank/state_owned get softer recommendations unless confirmed overdue exists
    - Freeze credit only when confirmed overdue >= 90 days OR (score >= 85 AND confirmed overdue)
    - VERY_HIGH requires confirmed overdue OR extreme score + material amount
    """
    # ── Extract & normalise inputs ────────────────────────────────────────────
    display_score: int        = int(customer_facts.get("display_score") or 0)
    overdue_days: int         = int(customer_facts.get("overdue_days") or 0)
    overdue_amount: float     = float(customer_facts.get("overdue_amount") or 0.0)
    outstanding: float        = float(customer_facts.get("outstanding") or 0.0)
    customer_type: str        = str(customer_facts.get("customer_type") or "enterprise").lower()
    payment_deterioration     = customer_facts.get("payment_deterioration")   # bool | None
    trend_severity: str       = str(customer_facts.get("trend_severity") or "low").lower()
    collection_history        = str(customer_facts.get("collection_history") or "").lower()
    sla_breach_days: Optional[int] = customer_facts.get("sla_breach_days")
    overdue_status: str       = str(customer_facts.get("overdue_status") or "unknown").lower()

    is_sensitive_type = customer_type in _SENSITIVE_TYPES
    confirmed_overdue = _is_confirmed_overdue(overdue_days, overdue_status)
    material_overdue  = _is_material_overdue(overdue_amount, outstanding, overdue_days)
    previously_escalated = "escalated" in collection_history
    sla_breached = sla_breach_days is not None and sla_breach_days > 0

    logger.info(
        "[TRACE_COLLECTION_RECOMMENDATION] score=%d overdue_days=%d overdue_status=%s "
        "confirmed=%s material=%s ctype=%s trend=%s sla_breach=%s",
        display_score, overdue_days, overdue_status,
        confirmed_overdue, material_overdue, customer_type, trend_severity, sla_breach_days,
    )

    # ── Hard gate: zero-debt monitoring-only mode ─────────────────────────────
    # No collection action is appropriate when there is nothing to collect.
    # This fires when ALL of: outstanding=0, overdue_days=0, overdue_amount=0.
    no_active_debt = outstanding <= 0 and overdue_days <= 0 and overdue_amount <= 0
    if no_active_debt:
        print(
            f"[TRACE_COLLECTION_GATING] debt=0 overdue=0 monitoring_only=True "
            f"score={display_score} ctype={customer_type}",
            flush=True,
        )
        logger.info(
            "[TRACE_COLLECTION_GATING] outstanding=0 overdue_days=0 overdue_amount=0 "
            "→ monitoring_only=True; suppressing all collection actions",
        )
        return {
            "priority_level":             "LOW",
            "urgency":                    "Theo dõi định kỳ",
            "recommended_actions":        [
                "Theo dõi chu kỳ thanh toán của khách hàng",
                "Tiếp tục giám sát hành vi thanh toán thường xuyên",
                "Theo dõi invoice mới phát sinh",
            ],
            "escalation_needed":          False,
            "freeze_credit_recommended":  False,
            "followup_window_hours":      168,
            "rationale": (
                "Khách hàng hiện chưa phát sinh công nợ cần thu hồi. "
                "Chưa cần follow-up thu hồi công nợ ở thời điểm hiện tại."
            ),
            "monitoring_only":            True,
        }

    # ── Determine priority level ──────────────────────────────────────────────

    # VERY_HIGH: critical overdue confirmed OR (extreme score + confirmed overdue)
    is_very_high = (
        (confirmed_overdue and overdue_days >= _OVERDUE_CRITICAL)
        or (display_score >= _SCORE_VERY_HIGH and confirmed_overdue and material_overdue)
        or (previously_escalated and confirmed_overdue and overdue_days >= _OVERDUE_HIGH)
    )

    # Soften if sensitive type without confirmed overdue
    if is_sensitive_type and not confirmed_overdue:
        is_very_high = False

    # HIGH
    is_high = not is_very_high and (
        (confirmed_overdue and overdue_days >= _OVERDUE_HIGH)
        or (display_score >= _SCORE_HIGH and confirmed_overdue)
        or (display_score >= _SCORE_VERY_HIGH and not is_sensitive_type)
        or (sla_breached and confirmed_overdue)
    )

    # MEDIUM
    is_medium = not is_very_high and not is_high and (
        display_score >= _SCORE_MEDIUM
        or (overdue_days > _OVERDUE_MEDIUM and not is_sensitive_type)
        or (payment_deterioration is True and display_score >= 40)
        or (trend_severity == "high" and display_score >= 40)
    )

    if is_very_high:
        priority_level = "VERY_HIGH"
    elif is_high:
        priority_level = "HIGH"
    elif is_medium:
        priority_level = "MEDIUM"
    else:
        priority_level = "LOW"

    logger.info("[TRACE_COLLECTION_PRIORITY] priority=%s score=%d overdue_days=%d ctype=%s",
                priority_level, display_score, overdue_days, customer_type)

    # ── Build recommended actions ─────────────────────────────────────────────
    actions: list[str] = []

    if priority_level == "VERY_HIGH":
        actions.append("Báo cáo ngay lên quản lý tài chính để leo thang xử lý")
        actions.append("Tạm dừng cấp hạn mức tín dụng mới cho khách hàng này")
        actions.append("Khởi động quy trình thu hồi thủ công và giám sát hàng ngày")
        if confirmed_overdue and overdue_days >= _OVERDUE_CRITICAL:
            actions.append(f"Xác nhận kế hoạch trả nợ cho khoản quá hạn {overdue_days} ngày")
        if not is_sensitive_type:
            actions.append("Hạn chế phê duyệt đơn hàng/hóa đơn mới cho đến khi thanh toán")

    elif priority_level == "HIGH":
        actions.append("Nhân viên thu hồi gọi điện xác nhận kế hoạch thanh toán trong 48 giờ")
        actions.append("Hạn chế phê duyệt hóa đơn mới cho đến khi có cam kết thanh toán")
        if confirmed_overdue:
            actions.append(f"Yêu cầu xác nhận kế hoạch thanh toán cho khoản quá hạn {overdue_days} ngày")
        if sla_breached:
            actions.append(f"SLA đã vi phạm {sla_breach_days} ngày — yêu cầu giải trình ngay")
        if is_sensitive_type:
            actions.append("Gửi công văn nhắc nợ chính thức (phù hợp quy trình đặc thù khách hàng này)")
        else:
            actions.append("Ghi nhận kế hoạch trả nợ chính thức có xác nhận")

    elif priority_level == "MEDIUM":
        actions.append("Follow-up qua điện thoại hoặc email trong 5–7 ngày tới")
        actions.append("Rà soát lịch sử thanh toán 3 tháng gần nhất")
        if payment_deterioration:
            actions.append("Hành vi thanh toán đang xấu đi — đặt cảnh báo theo dõi tự động")
        if trend_severity == "high":
            actions.append("Xu hướng rủi ro tăng cao — tăng tần suất theo dõi lên hàng tuần")
        if overdue_days > 0:
            actions.append(f"Xác nhận trạng thái thanh toán cho khoản tồn đọng {overdue_days} ngày")

    else:  # LOW
        actions.append("Duy trì theo dõi định kỳ trong chu kỳ thanh toán")
        actions.append("Gửi nhắc nhở tự động nếu đến gần kỳ hạn thanh toán")

    # ── Escalation & freeze credit flags ─────────────────────────────────────
    escalation_needed = priority_level == "VERY_HIGH" or previously_escalated
    # Freeze credit: only for confirmed overdue >= 90 days, or very high + material
    freeze_credit_recommended = (
        (confirmed_overdue and overdue_days >= _OVERDUE_CRITICAL and not is_sensitive_type)
        or (priority_level == "VERY_HIGH" and material_overdue and not is_sensitive_type)
    )

    # ── Follow-up window ──────────────────────────────────────────────────────
    followup_hours_map = {
        "VERY_HIGH": 24,
        "HIGH":      48,
        "MEDIUM":    120,  # 5 days
        "LOW":       168,  # 7 days
    }
    followup_window_hours = followup_hours_map[priority_level]

    # ── Urgency label (Vietnamese) ────────────────────────────────────────────
    urgency_map = {
        "VERY_HIGH": "Khẩn cấp — xử lý ngay trong ngày",
        "HIGH":      "Ưu tiên cao — xử lý trong 48 giờ",
        "MEDIUM":    "Cần theo dõi — follow-up trong 5–7 ngày",
        "LOW":       "Theo dõi định kỳ",
    }
    urgency = urgency_map[priority_level]

    # ── Rationale ─────────────────────────────────────────────────────────────
    rationale_parts = [f"Điểm rủi ro hiển thị: {display_score}/100"]
    if overdue_days > 0:
        rationale_parts.append(f"Quá hạn {overdue_days} ngày (trạng thái: {overdue_status})")
    if payment_deterioration:
        rationale_parts.append("Hành vi thanh toán đang xấu đi")
    if trend_severity in ("high", "medium"):
        rationale_parts.append(f"Xu hướng rủi ro: {trend_severity}")
    if is_sensitive_type:
        rationale_parts.append(f"Đối tượng đặc thù ({customer_type}) — áp dụng quy trình nhẹ hơn")
    if sla_breached:
        rationale_parts.append(f"SLA vi phạm {sla_breach_days} ngày")
    rationale = ". ".join(rationale_parts)

    result = {
        "priority_level":            priority_level,
        "urgency":                   urgency,
        "recommended_actions":       actions[:5],
        "escalation_needed":         escalation_needed,
        "freeze_credit_recommended": freeze_credit_recommended,
        "followup_window_hours":     followup_window_hours,
        "rationale":                 rationale,
        "monitoring_only":           False,
    }

    logger.debug(
        "[TRACE_COLLECTION_RECOMMENDATION] result priority=%s escalation=%s freeze=%s n_actions=%d",
        priority_level, escalation_needed, freeze_credit_recommended, len(result["recommended_actions"]),
    )
    return result

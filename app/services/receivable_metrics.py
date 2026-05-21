"""
app/services/receivable_metrics.py

FINANCIAL DATA CONTRACT — single authoritative source for all receivable/risk metrics.

Every metric consumed by APIs, Copilot, or the frontend must be computed here.
No other module should re-implement these calculations.

FIELD DEFINITIONS
─────────────────
total_receivable        sum of all unpaid invoice amounts for a customer
customer_outstanding    alias for total_receivable (≥ 0)
overdue_amount          unpaid amount whose due_date < reference_date
                          • None  = due_date unavailable (show "Chưa đủ dữ liệu kỳ hạn thanh toán")
                          • 0.0   = no confirmed overdue
                          • > 0   = confirmed or estimated overdue amount
overdue_days            days since last confirmed payment (0 = paid recently or unknown)
overdue_ratio           overdue_amount / customer_outstanding  (None if overdue_amount is None)
ai_warning_score        0–100 from ML model or gold aging score × 100
collection_priority     0–1 composite urgency score (materiality-weighted)
data_quality_status     "valid" | "warning" | "invalid"
data_quality_message    human-readable reason when status != "valid"

OVERDUE SEMANTICS
─────────────────
The mart CSV does NOT carry per-invoice due-dates as aggregated dollar amounts.
Overdue amounts are therefore derived from aging_days_since_last_payment:

    days = 9999 (sentinel)  → no payment history → overdue_status = "unknown"
    days = 0                → no overdue activity confirmed → overdue_amount = 0
    days > 0 (valid)        → overdue activity confirmed; overdue_amount is estimated
                              as customer_outstanding (conservative upper bound)
                              data_quality_status = "warning" (estimated, not invoice-exact)

When the gold/mart layer adds per-invoice aging bucket VND amounts, replace
compute_overdue_from_mart_row() with an exact computation and set status = "valid".

CONSISTENCY GUARDRAILS
──────────────────────
  overdue_amount ≤ customer_outstanding          (enforced by validate_metric_consistency)
  customer_outstanding ≤ portfolio_total * 1.001
  overdue_ratio = overdue_amount / customer_outstanding
  if overdue_ratio ≥ 0.90 → risk band cannot be LOW
  if overdue_amount = 0   → risk_band cannot be HIGH (no confirmed delinquency)
  small debt (<50M) cannot produce collection_priority ≥ 0.45 (Ưu tiên cao)

TRACE MARKERS (temporary debug — remove after validation period)
─────────────────────────────────────────────────────────────────
  [TRACE_METRIC_CONTRACT]   — metric computation path
  [TRACE_OVERDUE_CALCULATION] — overdue_amount derivation
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, Sequence

import pandas as pd

logger = logging.getLogger(__name__)

# ─── Constants ────────────────────────────────────────────────────────────────

_AGING_SENTINEL = 9999          # gold layer sentinel: no payment history
_MAX_VALID_DAYS = 3650          # > 10 years → data error
_TOL = 1.001                    # floating-point tolerance for boundary checks

# Financial materiality thresholds (VND)
DEBT_TRIVIAL_MAX   =    10_000_000   # < 10M : trifling
DEBT_SMALL_MAX     =    50_000_000   # < 50M : small
DEBT_MATERIAL_MIN  =   500_000_000   # ≥ 500M: material
DEBT_LARGE_MIN     = 1_000_000_000   # ≥ 1B  : large

# UI placeholder shown when a metric cannot be validated
UNKNOWN_OVERDUE_DISPLAY = "Chưa đủ dữ liệu kỳ hạn thanh toán"

# Hard business rule: zero-debt customers cannot exceed this collection risk score.
# Applies when: outstanding <= 0 AND overdue_amount <= 0 AND overdue_days <= 0.
ZERO_DEBT_COLLECTION_RISK_CAP = 25


# ─── Enums ────────────────────────────────────────────────────────────────────

class OverdueStatus(str, Enum):
    KNOWN_ZERO  = "known_zero"   # confirmed no overdue (days = 0)
    ESTIMATED   = "estimated"    # days > 0 → outstanding used as upper-bound estimate
    UNKNOWN     = "unknown"      # no payment history (sentinel) or missing data


class DataQualityStatus(str, Enum):
    VALID   = "valid"    # all invariants hold, numbers are reliable
    WARNING = "warning"  # plausible but contains estimated values
    INVALID = "invalid"  # invariant violated — suppress financial amounts in UI


# ─── Dataclass ────────────────────────────────────────────────────────────────

@dataclass
class CustomerReceivableMetrics:
    """
    Complete, validated financial snapshot for a single customer.
    Produced exclusively by compute_customer_receivable_metrics().
    """
    customer_id:            str
    customer_name:          str

    # Core receivable
    customer_outstanding:   float           # total unpaid (≥ 0)

    # Overdue
    overdue_amount:         Optional[float]  # None = unknown; 0 = no overdue; >0 = overdue amt
    overdue_status:         OverdueStatus
    overdue_days:           int              # 0 if unavailable
    overdue_ratio:          Optional[float]  # None when overdue_amount is None

    # Risk
    ai_warning_score:       float            # 0–100
    collection_priority:    float            # 0–1

    # Portfolio context (used for scope validation)
    portfolio_total:        float

    # Data quality
    data_quality_status:    DataQualityStatus
    data_quality_message:   str              # empty string when status = VALID

    # Constraint violations (populated by validate_metric_consistency)
    violations:             list[str] = field(default_factory=list)

    @property
    def overdue_display(self) -> Optional[str]:
        """UI-safe formatted overdue string.  None → caller should show UNKNOWN_OVERDUE_DISPLAY."""
        if self.data_quality_status == DataQualityStatus.INVALID:
            return None
        if self.overdue_status == OverdueStatus.UNKNOWN:
            return None
        if self.overdue_amount == 0.0:
            return "0"
        if self.overdue_amount is not None:
            return _fmt_bn(self.overdue_amount)
        return None

    @property
    def is_overdue_amount_reliable(self) -> bool:
        return (
            self.overdue_amount is not None
            and self.overdue_status != OverdueStatus.UNKNOWN
            and self.data_quality_status != DataQualityStatus.INVALID
        )


# ─── Formatting helpers ───────────────────────────────────────────────────────

def _fmt_bn(v: float) -> str:
    if v >= 1e9:
        return f"{v / 1e9:.2f} tỷ"
    if v >= 1e6:
        return f"{v / 1e6:.0f} triệu"
    return f"{v:,.0f} đ"


# ─── Overdue extraction from mart row ────────────────────────────────────────

def compute_overdue_from_mart_row(
    row: "pd.Series | dict",
    customer_outstanding: float,
) -> tuple[Optional[float], OverdueStatus, int]:
    """
    Derive (overdue_amount, overdue_status, overdue_days) from a mart/gold row.

    The mart does NOT have per-invoice due-date amounts.  We use
    aging_days_since_last_payment as a proxy signal only:

      sentinel (9999) or missing → UNKNOWN  → overdue_amount = None
      days = 0                   → KNOWN_ZERO → overdue_amount = 0.0
      0 < days < sentinel        → ESTIMATED  → overdue_amount = customer_outstanding
                                                (conservative upper bound)

    [TRACE_OVERDUE_CALCULATION] is emitted at DEBUG level.
    """
    # Extract raw days value
    raw_days = None
    for col in ("aging_days_since_last_payment", "avg_delay_days"):
        v = row.get(col, None) if hasattr(row, "get") else getattr(row, col, None)
        if v is not None and not (isinstance(v, float) and pd.isna(v)):
            raw_days = v
            break

    if raw_days is None:
        logger.debug(
            "[TRACE_OVERDUE_CALCULATION] no aging column found → UNKNOWN"
        )
        return None, OverdueStatus.UNKNOWN, 0

    try:
        days_int = int(raw_days)
    except (TypeError, ValueError):
        logger.debug(
            "[TRACE_OVERDUE_CALCULATION] raw_days=%r not numeric → UNKNOWN", raw_days
        )
        return None, OverdueStatus.UNKNOWN, 0

    # Sentinel: no payment history
    if days_int >= _AGING_SENTINEL:
        logger.debug(
            "[TRACE_OVERDUE_CALCULATION] sentinel=%d → UNKNOWN (no payment history)", days_int
        )
        return None, OverdueStatus.UNKNOWN, 0

    # Implausible value: > 10 years → treat as unknown
    if days_int > _MAX_VALID_DAYS:
        logger.warning(
            "[TRACE_OVERDUE_CALCULATION] days=%d > MAX_VALID=%d → UNKNOWN (data error)",
            days_int, _MAX_VALID_DAYS,
        )
        return None, OverdueStatus.UNKNOWN, 0

    if days_int <= 0:
        logger.debug("[TRACE_OVERDUE_CALCULATION] days=0 → KNOWN_ZERO")
        return 0.0, OverdueStatus.KNOWN_ZERO, 0

    # Confirmed overdue activity — use outstanding as conservative estimate
    # IMPORTANT: this is an ESTIMATE.  When per-invoice due-date amounts are
    # available in the mart, replace this with the exact aging-bucket sum.
    logger.debug(
        "[TRACE_OVERDUE_CALCULATION] days=%d → ESTIMATED overdue_amount=outstanding=%.0f",
        days_int, customer_outstanding,
    )
    return customer_outstanding, OverdueStatus.ESTIMATED, days_int


# ─── Consistency guardrails ───────────────────────────────────────────────────

def validate_metric_consistency(
    metrics: CustomerReceivableMetrics,
) -> list[str]:
    """
    Apply all financial consistency invariants.  Returns list of violation strings.
    Mutates metrics.violations and metrics.data_quality_status / data_quality_message
    if violations are found.

    Invariants:
      1. customer_outstanding >= 0
      2. overdue_amount <= customer_outstanding   (when overdue_amount is known)
      3. customer_outstanding <= portfolio_total * TOL
      4. if overdue_ratio >= 0.90 → risk band cannot be LOW (warning only, not suppression)
      5. if overdue_amount == 0 → ai_warning_score should not be >= 85 (warning)
    """
    violations: list[str] = []

    # 1. Non-negative outstanding
    if metrics.customer_outstanding < 0:
        violations.append(
            f"negative_outstanding: customer_outstanding={metrics.customer_outstanding:.0f}"
        )

    # 2. Overdue ≤ outstanding (when overdue is known)
    if (
        metrics.overdue_amount is not None
        and metrics.customer_outstanding > 0
        and metrics.overdue_amount > metrics.customer_outstanding * _TOL
    ):
        violations.append(
            f"overdue_exceeds_outstanding: overdue={metrics.overdue_amount:.0f} "
            f"> outstanding={metrics.customer_outstanding:.0f}"
        )

    # 3. Customer outstanding ≤ portfolio total
    if (
        metrics.portfolio_total > 0
        and metrics.customer_outstanding > metrics.portfolio_total * _TOL
    ):
        violations.append(
            f"customer_exceeds_portfolio: outstanding={metrics.customer_outstanding:.0f} "
            f"> portfolio_total={metrics.portfolio_total:.0f}"
        )

    # 4 & 5. Risk/overdue consistency (warnings — do not suppress, just note)
    consistency_warnings: list[str] = []
    if (
        metrics.overdue_ratio is not None
        and metrics.overdue_ratio >= 0.90
        and metrics.ai_warning_score < 40
    ):
        consistency_warnings.append(
            f"low_risk_but_high_overdue_ratio: ratio={metrics.overdue_ratio:.2%} "
            f"but ai_warning_score={metrics.ai_warning_score:.0f}"
        )
    if metrics.overdue_amount == 0.0 and metrics.ai_warning_score >= 85:
        consistency_warnings.append(
            f"high_risk_score_without_overdue: score={metrics.ai_warning_score:.0f} "
            f"but overdue=0 (score should be capped at 84)"
        )

    if consistency_warnings:
        logger.warning(
            "[TRACE_METRIC_CONTRACT] consistency warnings customer_id=%r: %s",
            metrics.customer_id, " | ".join(consistency_warnings),
        )

    # Apply violations to the metrics object
    metrics.violations = violations
    if violations:
        metrics.data_quality_status = DataQualityStatus.INVALID
        metrics.data_quality_message = " | ".join(violations)
        logger.warning(
            "[TRACE_METRIC_CONTRACT] INVALID customer_id=%r name=%r: %s",
            metrics.customer_id, metrics.customer_name, metrics.data_quality_message,
        )
    elif metrics.overdue_status == OverdueStatus.ESTIMATED:
        # Overdue amount is estimated, not exact — data is usable but flagged
        metrics.data_quality_status = DataQualityStatus.WARNING
        if not metrics.data_quality_message:
            metrics.data_quality_message = (
                "Số tiền quá hạn là ước tính từ lịch sử thanh toán "
                "(chưa có dữ liệu chi tiết từng hóa đơn)"
            )

    return violations


# ─── Main entry point ─────────────────────────────────────────────────────────

def compute_customer_receivable_metrics(
    row: "pd.Series | dict",
    *,
    customer_id: str,
    customer_name: str,
    customer_outstanding: float,
    portfolio_total: float,
    ai_warning_score: float,
    collection_priority: float,
    source_function: str = "",
) -> CustomerReceivableMetrics:
    """
    Compute and validate all receivable/risk metrics for a single customer.

    This is the ONLY function that may produce CustomerReceivableMetrics.
    Call it from every API endpoint and Copilot handler.

    [TRACE_METRIC_CONTRACT] is emitted at DEBUG level with full metric snapshot.
    """
    customer_outstanding = max(0.0, float(customer_outstanding))

    overdue_amount, overdue_status, overdue_days = compute_overdue_from_mart_row(
        row, customer_outstanding
    )

    overdue_ratio: Optional[float] = None
    if overdue_amount is not None and customer_outstanding > 0:
        overdue_ratio = round(overdue_amount / customer_outstanding, 4)

    metrics = CustomerReceivableMetrics(
        customer_id=str(customer_id),
        customer_name=str(customer_name),
        customer_outstanding=customer_outstanding,
        overdue_amount=overdue_amount,
        overdue_status=overdue_status,
        overdue_days=overdue_days,
        overdue_ratio=overdue_ratio,
        ai_warning_score=float(ai_warning_score),
        collection_priority=float(collection_priority),
        portfolio_total=float(portfolio_total),
        data_quality_status=DataQualityStatus.VALID,
        data_quality_message="",
    )

    validate_metric_consistency(metrics)

    logger.debug(
        "[TRACE_METRIC_CONTRACT] source=%r customer_id=%r name=%r "
        "outstanding=%.0f overdue_amount=%s overdue_status=%s overdue_days=%d "
        "overdue_ratio=%s ai_score=%.0f priority=%.4f dq_status=%s",
        source_function, customer_id, customer_name,
        customer_outstanding,
        f"{overdue_amount:.0f}" if overdue_amount is not None else "None",
        overdue_status.value,
        overdue_days,
        f"{overdue_ratio:.2%}" if overdue_ratio is not None else "None",
        ai_warning_score,
        collection_priority,
        metrics.data_quality_status.value,
    )

    return metrics


# ─── Materiality helpers (shared across API and Copilot) ─────────────────────

def materiality_tier(debt: float) -> str:
    if debt >= DEBT_LARGE_MIN:    return "large"
    if debt >= DEBT_MATERIAL_MIN: return "material"
    if debt >= DEBT_SMALL_MAX:    return "small"
    return "trivial"


def financial_exposure_label(debt: float) -> str:
    if debt >= DEBT_LARGE_MIN:    return "Cao"
    if debt >= DEBT_MATERIAL_MIN: return "Trung bình"
    if debt >= DEBT_SMALL_MAX:    return "Thấp"
    return "Không đáng kể"


def collection_priority_score(
    score: int, overdue: int, debt: float, portfolio_debt: float
) -> float:
    """
    Composite collection priority (0–1). Higher = more urgent.

    Weights: 55% overdue severity + 25% AI signal + 10% debt concentration + 10% base.
    Materiality multiplier: trivial=0.05 → small=0.30 → material=0.70 → large=1.00
    """
    tier = materiality_tier(debt)
    mat_w = {"large": 1.00, "material": 0.70, "small": 0.30, "trivial": 0.05}[tier]

    overdue_f = (
        1.00 if overdue > 90 else
        0.75 if overdue > 30 else
        0.50 if overdue >  0 else
        0.00
    )
    ai_f      = score / 100.0
    debt_conc = min(debt / portfolio_debt, 1.0) if portfolio_debt > 0 else 0.0

    raw = 0.55 * overdue_f + 0.25 * ai_f + 0.10 * debt_conc + 0.10
    return round(raw * mat_w, 4)


def priority_label(priority: float) -> str:
    if priority >= 0.45: return "Ưu tiên cao"
    if priority >= 0.20: return "Cần theo dõi"
    return "Theo dõi định kỳ"


# ─── Risk semantic split ──────────────────────────────────────────────────────
#
# Two distinct risk concepts:
#
#   collection_risk_score  — CURRENT receivable / collection risk.
#     Inputs: outstanding, overdue_amount, overdue_days, aging_90_plus.
#     Behavioral warning score used only as a minor supporting signal (≤15%).
#     Hard rule: if no current exposure, capped at ZERO_DEBT_COLLECTION_RISK_CAP (25).
#     Used by: collection priority, top-risk dashboard, follow-up recommendations.
#
#   behavioral_warning_score — FUTURE behavioral warning / early warning.
#     Inputs: ML early-warning model probability, payment trend, delay acceleration.
#     NOT capped by outstanding — can be high even with zero current debt.
#     Used by: early_warning_30d, SHAP explanation, behavior anomaly detection.
#
# [TRACE_RISK_SEMANTIC_SPLIT] emitted when the zero-debt cap applies.
# [TRACE_COLLECTION_RISK_SCORE] emitted with the final collection score.
# [TRACE_BEHAVIORAL_WARNING_SCORE] emitted with the behavioral score source.


def is_zero_debt_for_collection(
    customer_outstanding: float,
    overdue_amount: Optional[float],
    overdue_days: int,
) -> bool:
    """
    Returns True when a customer has NO current collection exposure.

    Hard business rule: if all three are ≤ 0, the customer must NOT be selected
    as top collection risk and collection_risk_score must be capped at
    ZERO_DEBT_COLLECTION_RISK_CAP (25).
    """
    return (
        customer_outstanding <= 0
        and (overdue_amount is None or overdue_amount <= 0)
        and overdue_days <= 0
    )


def compute_collection_risk_score(
    customer_outstanding: float,
    overdue_amount: Optional[float],
    overdue_days: int,
    behavioral_warning_score: float,
    *,
    customer_id: str = "",
) -> int:
    """
    Compute collection_risk_score (0–100) for a customer.

    Measures CURRENT receivable / collection risk — NOT future behavioral risk.

    Hard rule: if outstanding <= 0 AND overdue_amount <= 0 AND overdue_days <= 0
    → score is capped at ZERO_DEBT_COLLECTION_RISK_CAP (25).

    Weights (when debt exists):
      overdue severity   55%  (primary driver)
      overdue amount ratio 30%  (how much of outstanding is overdue)
      behavioral warning 15%  (minor supporting signal only)

    [TRACE_COLLECTION_RISK_SCORE] emitted at DEBUG level.
    [TRACE_BEHAVIORAL_WARNING_SCORE] emitted at DEBUG when score source is noted.
    [TRACE_RISK_SEMANTIC_SPLIT] emitted when zero-debt cap applies.
    """
    customer_outstanding = max(0.0, float(customer_outstanding))
    behavioral_warning_score = max(0.0, min(100.0, float(behavioral_warning_score)))

    if is_zero_debt_for_collection(customer_outstanding, overdue_amount, overdue_days):
        capped = min(int(behavioral_warning_score * 0.15), ZERO_DEBT_COLLECTION_RISK_CAP)
        logger.debug(
            "[TRACE_COLLECTION_RISK_SCORE] [TRACE_RISK_SEMANTIC_SPLIT] "
            "customer_id=%r ZERO_DEBT_CAP: behavioral=%.0f → collection=%d (cap=%d)",
            customer_id, behavioral_warning_score, capped, ZERO_DEBT_COLLECTION_RISK_CAP,
        )
        return capped

    # Overdue severity component (primary)
    if overdue_days >= 90:
        overdue_component = min(100, 50 + int(overdue_days / 365 * 50))
    elif overdue_days > 30:
        overdue_component = 35 + int((overdue_days - 30) / 60 * 15)
    elif overdue_days > 0:
        overdue_component = max(10, int(overdue_days / 30 * 35))
    else:
        overdue_component = 0

    # Overdue amount ratio component
    amount_component = 0
    if overdue_amount is not None and overdue_amount > 0 and customer_outstanding > 0:
        ratio = min(1.0, overdue_amount / customer_outstanding)
        amount_component = int(ratio * 100)

    # Behavioral warning as minor signal
    behavioral_component = int(behavioral_warning_score * 0.15)

    raw = (
        overdue_component * 0.55
        + amount_component * 0.30
        + behavioral_component * 0.15
    )
    score = min(100, int(raw))

    logger.debug(
        "[TRACE_COLLECTION_RISK_SCORE] [TRACE_BEHAVIORAL_WARNING_SCORE] "
        "customer_id=%r outstanding=%.0f overdue_days=%d overdue_amount=%s "
        "behavioral=%.0f → overdue_comp=%d amount_comp=%d behavioral_comp=%d collection_score=%d",
        customer_id, customer_outstanding, overdue_days,
        f"{overdue_amount:.0f}" if overdue_amount is not None else "None",
        behavioral_warning_score,
        overdue_component, amount_component, behavioral_component, score,
    )
    return score

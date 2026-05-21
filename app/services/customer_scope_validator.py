"""
customer_scope_validator.py

Reusable guard for customer-level financial metrics.

INVARIANTS that must hold for every customer record:
  1. customer_outstanding  <=  portfolio_total_outstanding * 1.01
  2. customer_overdue      <=  customer_outstanding * 1.01
  3. customer_outstanding  >=  0

Violations indicate that a portfolio-level or group-level sum has been
accidentally used as a customer-level number — a data-scope bug.

Usage:
    from services.customer_scope_validator import validate_customer_scope_metrics

    ok, warnings = validate_customer_scope_metrics(
        customer_id="KH001",
        customer_name="Công Ty ABC",
        customer_outstanding=7_140_000_000,
        customer_overdue=7_140_000_000,
        portfolio_total_outstanding=28_650_000_000,
        risky_portfolio_debt=8_530_000_000,
        source_function="_compute_top_risk_records",
        source_columns=["cumulative_outstanding"],
    )
    if not ok:
        # suppress from UI — show INVALID_DISPLAY instead of the money amount
        ...
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Sequence

logger = logging.getLogger(__name__)

# UI placeholder shown instead of a suspicious money amount.
INVALID_DISPLAY = "Chưa xác minh được số liệu khách hàng"

# Tolerance for floating-point rounding between sources (0.1% = 0.001).
_TOL = 1.001


@dataclass
class ScopeViolation:
    rule: str
    detail: str


@dataclass
class ScopeValidationResult:
    is_valid: bool
    violations: list[ScopeViolation] = field(default_factory=list)

    @property
    def warning_message(self) -> str | None:
        if not self.violations:
            return None
        return "; ".join(v.rule for v in self.violations)

    @property
    def data_quality_status(self) -> str:
        """Structured status string: 'valid' | 'invalid'."""
        return "valid" if self.is_valid else "invalid"

    @property
    def data_quality_message(self) -> str:
        """Human-readable message for the UI. Empty string when valid."""
        if self.is_valid:
            return ""
        return INVALID_DISPLAY


def validate_customer_scope_metrics(
    customer_id: str,
    customer_name: str,
    customer_outstanding: float,
    customer_overdue: float,
    portfolio_total_outstanding: float,
    risky_portfolio_debt: float,
    source_function: str,
    source_columns: Sequence[str],
) -> ScopeValidationResult:
    """
    Validate that customer-level financial metrics are scoped to a single customer.

    Args:
        customer_id:                 Identifier of the customer being validated.
        customer_name:               Display name (for logging).
        customer_outstanding:        Customer's outstanding balance (receivable).
        customer_overdue:            Overdue portion of customer_outstanding.
        portfolio_total_outstanding: Sum of all customers' outstanding in the mart.
        risky_portfolio_debt:        Sum of outstanding for HIGH-risk customers only.
        source_function:             Name of the calling function (for log tracing).
        source_columns:              Column names used to derive the customer metrics.

    Returns:
        ScopeValidationResult — is_valid=True when all invariants hold.
        On any violation, logs [DATA_SCOPE_VIOLATION] at WARNING level.
    """
    violations: list[ScopeViolation] = []

    # ── 1. Non-negative ──────────────────────────────────────────────────────
    if customer_outstanding < 0:
        violations.append(ScopeViolation(
            rule="negative_outstanding",
            detail=(
                f"customer_outstanding={customer_outstanding:.0f} is negative — "
                f"clip to 0 before aggregating"
            ),
        ))

    if customer_overdue < 0:
        violations.append(ScopeViolation(
            rule="negative_overdue",
            detail=f"customer_overdue={customer_overdue:.0f} is negative",
        ))

    # ── 2. Overdue must not exceed outstanding ────────────────────────────────
    if customer_outstanding > 0 and customer_overdue > customer_outstanding * _TOL:
        violations.append(ScopeViolation(
            rule="overdue_exceeds_outstanding",
            detail=(
                f"customer_overdue={customer_overdue:.0f} > "
                f"customer_outstanding={customer_outstanding:.0f} — "
                f"overdue is a subset of outstanding, this is impossible"
            ),
        ))

    # ── 3. Customer cannot exceed portfolio total ────────────────────────────
    if portfolio_total_outstanding > 0 and customer_outstanding > portfolio_total_outstanding * _TOL:
        violations.append(ScopeViolation(
            rule="customer_exceeds_portfolio",
            detail=(
                f"customer_outstanding={customer_outstanding:.0f} > "
                f"portfolio_total={portfolio_total_outstanding:.0f} — "
                f"likely cumulative_sales used instead of cumulative_outstanding, "
                f"or an unfiltered dataframe sum was assigned to a customer row"
            ),
        ))

    if violations:
        _log_violation(
            customer_id=customer_id,
            customer_name=customer_name,
            customer_outstanding=customer_outstanding,
            customer_overdue=customer_overdue,
            portfolio_total_outstanding=portfolio_total_outstanding,
            risky_portfolio_debt=risky_portfolio_debt,
            source_function=source_function,
            source_columns=list(source_columns),
            violations=violations,
        )

    return ScopeValidationResult(is_valid=len(violations) == 0, violations=violations)


def _log_violation(
    *,
    customer_id: str,
    customer_name: str,
    customer_outstanding: float,
    customer_overdue: float,
    portfolio_total_outstanding: float,
    risky_portfolio_debt: float,
    source_function: str,
    source_columns: list[str],
    violations: list[ScopeViolation],
) -> None:
    rules = [v.rule for v in violations]
    details = " | ".join(v.detail for v in violations)

    msg = (
        f"[DATA_SCOPE_VIOLATION] "
        f"customer_id={customer_id!r} "
        f"customer_name={customer_name!r} "
        f"customer_outstanding={customer_outstanding:.0f} "
        f"customer_overdue={customer_overdue:.0f} "
        f"portfolio_total_outstanding={portfolio_total_outstanding:.0f} "
        f"risky_portfolio_debt={risky_portfolio_debt:.0f} "
        f"source_function={source_function!r} "
        f"source_columns={source_columns} "
        f"rules={rules} "
        f"details=[{details}]"
    )
    logger.warning(msg)
    # Also print so it appears in Flask/Gunicorn stdout without log-level filtering.
    print(msg, flush=True)

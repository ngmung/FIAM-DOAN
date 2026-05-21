"""
app/services/risk_score_calibration.py

Risk Score Display Calibration
=======================================================

Separates raw model probability from the UI display score so the dashboard
never shows 100/100 for customers without confirmed serious overdue.

Algorithm
---------
1. Portfolio-batch path (calibrate_portfolio_dataframe):
   - Computes percentile rank of risk_score_100 across the full latest snapshot.
   - Maps rank → display score using four bands:
       top 1%  → 95–99
       top 5%  → 85–95
       top 20% → 70–85
       rest    → 0–70
   - Then applies per-customer policy caps.

2. Single-customer path (calibrate_display_risk_score):
   - No portfolio context → uses a compressed formula (max 89 without overdue).
   - Policy caps are the same.

Policy caps
-----------
  known_zero overdue  → cap 89  (75 for government/bank/state-owned)
  unknown overdue     → cap 84  (75 for government/bank/state-owned)
  estimated < 90 d    → cap 89
  extreme case        → up to 100  (overdue_status=estimated, ≥90 days, ≥500 M VND)
  100/100 is ONLY possible for extreme case.

Public API
----------
    calibrate_display_risk_score(...)
    calibrate_portfolio_dataframe(df)
"""

import logging
from typing import Optional

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

# ─── Thresholds ──────────────────────────────────────────────────────────────

_MATERIAL_OVERDUE_MIN = 500_000_000   # 500 M VND — material significance
_EXTREME_OVERDUE_DAYS = 90            # days for "extreme" classification

_CAP_NO_OVERDUE      = 89   # known_zero or estimated <90 d
_CAP_UNKNOWN_OVERDUE = 84   # overdue status unknown
_CAP_GOVT_NO_OVERDUE = 75   # government / bank / state-owned, no confirmed overdue

# ─── Overdue status constants (mirrors OverdueStatus enum) ───────────────────

_OVD_KNOWN_ZERO = "known_zero"
_OVD_ESTIMATED  = "estimated"
_OVD_UNKNOWN    = "unknown"

# ─── Customer-type classification (minimal, avoids circular imports) ──────────

_GOVT_KW = (
    "ủy ban", "bộ ", "cục ", "vụ ", "sở ", "ubnd", "cộng hòa",
    "kiểm toán nhà nước", "kho bạc", "ban quản lý",
    "hội đồng nhân dân", "ban chỉ đạo",
)
_BANK_KW = (
    "ngân hàng", "nhtm", "nhnn", "vietcombank", "vietinbank", "bidv",
    "agribank", "vpbank", "techcombank", "mbbank", "acb", "sacombank",
)
_STATE_KW = (
    "tổng công ty", "petrovietnam", "pvn", "evn ", "vnpt", "viettel",
    "tập đoàn điện lực",
)

_GOV_TYPES = frozenset({"government", "bank", "state_owned"})


def _classify_customer_type(name: str) -> str:
    """Lightweight customer-type classifier (government/bank/state_owned/enterprise)."""
    n = (name or "").lower()
    for kw in _GOVT_KW:
        if kw in n:
            return "government"
    for kw in _BANK_KW:
        if kw in n:
            return "bank"
    for kw in _STATE_KW:
        if kw in n:
            return "state_owned"
    return "enterprise"


# ─── Percentile → score mapping ───────────────────────────────────────────────

def _percentile_to_score(rank: float) -> float:
    """Map 0–1 percentile rank to 0–99 display score.

    Bands:
        rank ≥ 0.99  → 95–99
        rank ≥ 0.95  → 85–95
        rank ≥ 0.80  → 70–85
        rank  < 0.80 → 0–70
    """
    if rank >= 0.99:
        t = (rank - 0.99) / 0.01
        return 95.0 + t * 4.0
    if rank >= 0.95:
        t = (rank - 0.95) / 0.04
        return 85.0 + t * 10.0
    if rank >= 0.80:
        t = (rank - 0.80) / 0.15
        return 70.0 + t * 15.0
    t = rank / 0.80
    return t * 70.0


def _raw_to_score_single(raw: float) -> float:
    """Compressed formula when no portfolio percentile context is available.

    Maps raw 0–100 → compressed 0–89:
        0   → 0
        60  → 60
        90  → 84
        100 → 89
    """
    if raw <= 60.0:
        return raw
    if raw <= 90.0:
        return 60.0 + (raw - 60.0) * 0.8
    return 84.0 + (raw - 90.0) * 0.5


def _score_to_band(score: float) -> str:
    if score >= 85:
        return "very_high"
    if score >= 65:
        return "high"
    if score >= 35:
        return "medium"
    return "low"


_BAND_LABEL_VI = {
    "very_high": "Rất cao",
    "high": "Cao",
    "medium": "Trung bình",
    "low": "Thấp",
}

_BAND_TO_RISK_LEVEL = {
    "very_high": "HIGH",
    "high": "HIGH",
    "medium": "MEDIUM",
    "low": "LOW",
}


# ─── Core calibration function ────────────────────────────────────────────────

def calibrate_display_risk_score(
    model_probability: float,
    raw_score: float,
    overdue_status: str,
    overdue_days: int,
    overdue_amount: float,
    customer_outstanding: float,
    payment_behavior_flags: Optional[dict] = None,
    percentile_rank: Optional[float] = None,
    customer_type: Optional[str] = None,
    customer_id: Optional[str] = None,
) -> dict:
    """
    Calibrate raw model probability/score → safe display score.

    Args:
        model_probability    -- raw model probability 0–100
        raw_score            -- raw 0–100 score from mart
        overdue_status       -- "known_zero" | "estimated" | "unknown"
        overdue_days         -- int (0 = no overdue)
        overdue_amount       -- float (VND)
        customer_outstanding -- float (VND)
        payment_behavior_flags -- optional extra flags (unused, reserved)
        percentile_rank      -- float 0–1 (from portfolio); None = single-customer formula
        customer_type        -- "government" | "bank" | "state_owned" | "enterprise" | None
        customer_id          -- for trace logging only

    Returns:
        display_score_100  int     0–100 calibrated display score
        display_band       str     "low" | "medium" | "high" | "very_high"
        display_label_vi   str     Vietnamese label
        score_explanation  str     explanation
        is_extreme_case    bool    True = 90+ days confirmed + material amount
        cap_reason         str|None  why score was capped (None = no cap)
        raw_probability    float   preserved input
        raw_score          float   preserved input
    """
    raw_prob  = float(model_probability or 0.0)
    raw_scr   = float(raw_score or 0.0)
    best_raw  = max(raw_prob, raw_scr)

    overdue_days         = int(overdue_days or 0)
    overdue_amount       = float(overdue_amount or 0.0)
    customer_outstanding = float(customer_outstanding or 0.0)
    overdue_status       = str(overdue_status or _OVD_UNKNOWN).lower().strip()
    customer_type        = str(customer_type or "enterprise").lower().strip()
    cid_label            = str(customer_id or "?")

    # ── Is extreme case? ─────────────────────────────────────────────────────
    is_material = (
        overdue_amount >= _MATERIAL_OVERDUE_MIN
        or (
            customer_outstanding > 0
            and overdue_amount >= customer_outstanding * 0.30
        )
    )
    is_extreme = (
        overdue_status == _OVD_ESTIMATED
        and overdue_days >= _EXTREME_OVERDUE_DAYS
        and is_material
    )

    # ── Base display score ────────────────────────────────────────────────────
    if percentile_rank is not None:
        rank       = float(np.clip(percentile_rank, 0.0, 1.0))
        base_score = _percentile_to_score(rank)
    else:
        base_score = _raw_to_score_single(best_raw)

    # ── Apply policy caps / boosts ────────────────────────────────────────────
    cap_reason: Optional[str] = None
    explanation_parts: list[str] = []

    if is_extreme:
        # Confirmed severe overdue — allow score to reach up to 100
        final_score = min(100.0, base_score + 10.0)
        explanation_parts.append(
            f"Quá hạn xác nhận {overdue_days} ngày với giá trị đáng kể."
        )
    elif overdue_status == _OVD_KNOWN_ZERO:
        cap = _CAP_GOVT_NO_OVERDUE if customer_type in _GOV_TYPES else _CAP_NO_OVERDUE
        final_score = min(base_score, float(cap))
        cap_reason  = (
            "government_no_overdue" if customer_type in _GOV_TYPES else "known_zero_overdue"
        )
        explanation_parts.append("Chưa có quá hạn xác nhận — điểm được giới hạn.")
        if customer_type in _GOV_TYPES:
            explanation_parts.append("Tổ chức chính phủ/nhà nước/ngân hàng — chuẩn mực điều chỉnh giảm.")
    elif overdue_status == _OVD_UNKNOWN:
        cap = _CAP_GOVT_NO_OVERDUE if customer_type in _GOV_TYPES else _CAP_UNKNOWN_OVERDUE
        final_score = min(base_score, float(cap))
        cap_reason  = (
            "government_unknown_overdue" if customer_type in _GOV_TYPES else "unknown_overdue"
        )
        explanation_parts.append("Chưa đủ dữ liệu kỳ hạn — điểm giới hạn thận trọng.")
        if customer_type in _GOV_TYPES:
            explanation_parts.append("Tổ chức chính phủ/nhà nước/ngân hàng — chuẩn mực điều chỉnh giảm.")
    else:
        # estimated overdue but < 90 days or non-material
        if customer_type in _GOV_TYPES:
            final_score = min(base_score, float(_CAP_GOVT_NO_OVERDUE))
            cap_reason  = "government_customer"
            explanation_parts.append(
                "Tổ chức chính phủ/nhà nước/ngân hàng — chuẩn mực điều chỉnh giảm."
            )
        else:
            final_score = min(base_score, float(_CAP_NO_OVERDUE))
            if overdue_days > 0:
                explanation_parts.append(f"Tín hiệu quá hạn {overdue_days} ngày — cảnh báo theo dõi.")
            else:
                cap_reason = "no_confirmed_overdue"
                explanation_parts.append("Cảnh báo cao — chưa có quá hạn xác nhận.")

    display_score = int(round(float(np.clip(final_score, 0.0, 100.0))))
    display_band  = _score_to_band(display_score)
    label_vi      = _BAND_LABEL_VI[display_band]
    score_explanation = " ".join(explanation_parts) or "Điểm cảnh báo nội bộ dựa trên tín hiệu dữ liệu."

    print(
        f"[TRACE_RISK_SCORE_CALIBRATION] "
        f"customer_id={cid_label} "
        f"raw_probability={raw_prob:.1f} "
        f"display_score={display_score} "
        f"cap_reason={cap_reason!r} "
        f"extreme_case={is_extreme} "
        f"overdue_status={overdue_status} "
        f"overdue_days={overdue_days} "
        f"customer_type={customer_type}",
        flush=True,
    )
    logger.debug(
        "[TRACE_RISK_SCORE_CALIBRATION] cid=%s raw=%.1f display=%d cap=%s extreme=%s",
        cid_label, raw_prob, display_score, cap_reason, is_extreme,
    )

    return {
        "display_score_100": display_score,
        "display_band":      display_band,
        "display_label_vi":  label_vi,
        "score_explanation": score_explanation,
        "is_extreme_case":   is_extreme,
        "cap_reason":        cap_reason,
        "raw_probability":   raw_prob,
        "raw_score":         raw_scr,
    }


# ─── Portfolio batch ──────────────────────────────────────────────────────────

def calibrate_portfolio_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """
    Add display_risk_score_100 and display_risk_band columns to a latest-snapshot df.

    Uses portfolio-wide percentile ranking so many similar raw scores do NOT
    all map to 100.  Per-customer policy caps are then applied.

    Input must be a latest-per-customer snapshot (one row per customer).
    Required column: risk_score_100
    Optional:        risk_probability, aging_days_since_last_payment,
                     avg_delay_days, outstanding, cumulative_outstanding,
                     overdue_debt, collection_gap, customer_name, customer_id

    Returns a copy with two new columns:
        display_risk_score_100  int
        display_risk_band       str ("low" | "medium" | "high" | "very_high")
    """
    if df is None or df.empty:
        return df

    out = df.copy()

    # ── Raw score vector ──────────────────────────────────────────────────────
    raw_scores = pd.to_numeric(
        out.get("risk_score_100", pd.Series(0.0, index=out.index)),
        errors="coerce",
    ).fillna(0.0)

    raw_probs = pd.to_numeric(
        out.get("risk_probability", pd.Series(0.0, index=out.index)),
        errors="coerce",
    ).fillna(0.0) * 100.0  # convert 0–1 → 0–100

    n = len(out)

    # ── Percentile ranks ──────────────────────────────────────────────────────
    try:
        from scipy.stats import rankdata  # type: ignore[import]
        ranks: np.ndarray = rankdata(raw_scores.values, method="average") / n
    except ImportError:
        order = raw_scores.values.argsort().argsort()
        ranks = (order + 1).astype(float) / n

    # ── Overdue days ──────────────────────────────────────────────────────────
    if "aging_days_since_last_payment" in out.columns:
        ovd_days_raw = pd.to_numeric(
            out["aging_days_since_last_payment"], errors="coerce"
        ).fillna(0.0)
        # sentinel 9999 = no payment history → treat as 0
        ovd_days = ovd_days_raw.where(
            (ovd_days_raw > 0) & (ovd_days_raw < 9999), other=0.0
        )
    elif "avg_delay_days" in out.columns:
        ovd_days = pd.to_numeric(out["avg_delay_days"], errors="coerce").fillna(0.0)
    else:
        ovd_days = pd.Series(0.0, index=out.index)

    # ── Overdue amount ────────────────────────────────────────────────────────
    for _ovd_col in ("overdue_debt", "collection_gap"):
        if _ovd_col in out.columns:
            ovd_amounts = pd.to_numeric(out[_ovd_col], errors="coerce").fillna(0.0).clip(lower=0)
            break
    else:
        ovd_amounts = pd.Series(0.0, index=out.index)

    # ── Outstanding ───────────────────────────────────────────────────────────
    for _out_col in ("outstanding", "cumulative_outstanding"):
        if _out_col in out.columns:
            outstandings = pd.to_numeric(out[_out_col], errors="coerce").fillna(0.0).clip(lower=0)
            break
    else:
        outstandings = pd.Series(0.0, index=out.index)

    # ── Overdue status (derived from days) ────────────────────────────────────
    def _derive_status(days: float) -> str:
        d = float(days)
        if d <= 0:
            return _OVD_KNOWN_ZERO
        if d < 9999:
            return _OVD_ESTIMATED
        return _OVD_UNKNOWN

    ovd_statuses = ovd_days.apply(_derive_status)

    # ── Customer type ─────────────────────────────────────────────────────────
    if "customer_name" in out.columns:
        ctypes = out["customer_name"].astype(str).apply(_classify_customer_type)
    else:
        ctypes = pd.Series("enterprise", index=out.index)

    cids = out["customer_id"].astype(str) if "customer_id" in out.columns else pd.Series("?", index=out.index)

    # ── Calibrate per row ─────────────────────────────────────────────────────
    display_scores: list[int] = []
    display_bands:  list[str] = []

    for i in range(n):
        result = calibrate_display_risk_score(
            model_probability=float(raw_probs.iloc[i]),
            raw_score=float(raw_scores.iloc[i]),
            overdue_status=str(ovd_statuses.iloc[i]),
            overdue_days=int(ovd_days.iloc[i]),
            overdue_amount=float(ovd_amounts.iloc[i]),
            customer_outstanding=float(outstandings.iloc[i]),
            percentile_rank=float(ranks[i]),
            customer_type=str(ctypes.iloc[i]),
            customer_id=str(cids.iloc[i]),
        )
        display_scores.append(result["display_score_100"])
        display_bands.append(result["display_band"])

    out["display_risk_score_100"] = display_scores
    out["display_risk_band"]      = display_bands

    return out

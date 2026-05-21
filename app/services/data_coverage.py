"""
app/services/data_coverage.py

Data Coverage Detection and Time-Window Label Resolution
=========================================================

Detects the actual month span available in a mart snapshot DataFrame and
provides safe, coverage-aware time-window labels for ML explainability.

Problem
-------
Model features carry names like "late_ratio_12m" and "avg_delay_6m" that
imply multi-year historical depth.  At inference time these values are
*approximated* from a single mart snapshot, so displaying "12 tháng" on a
dataset that only covers 8 months creates a misleading impression.

Policy
------
  available_months >= 18 → use all labels as-is
  6 <= available_months < 18 → replace 12-month labels
  available_months < 6  → replace 12-month AND 6-month labels
  (3-month and 1-month labels are always kept — they match or exceed actual coverage)

Public API
----------
    detect_data_coverage(df)                → dict
    get_time_window_label(feature, months)  → dict   (display/label_vi/explanation)
    get_dynamic_feature_labels(months)      → (display_dict, label_vi_dict, expl_dict)
"""

import logging
from typing import Dict, Optional, Tuple

import pandas as pd

logger = logging.getLogger(__name__)

# ─── Thresholds ──────────────────────────────────────────────────────────────

_LONG_WINDOW_THRESHOLD  = 18  # months — below this, suppress 12m labels
_MID_WINDOW_THRESHOLD   =  6  # months — below this, also suppress 6m labels

# ─── Safe replacement labels ─────────────────────────────────────────────────

# Replaces "12 tháng" labels when available_months < 18
_SHORT_DISPLAY = {
    "late_ratio_12m":  "Xu hướng thanh toán chậm trong dữ liệu hiện có",
    "avg_delay_6m":    "Số ngày trễ trung bình giai đoạn theo dõi",
}
_SHORT_LABEL_VI = {
    "late_ratio_12m":  "Xu hướng trễ hạn toàn kỳ theo dõi",
    "avg_delay_6m":    "Số ngày trễ TB giai đoạn theo dõi",
}
_SHORT_EXPLANATION = {
    "late_ratio_12m": (
        "Xu hướng thanh toán chậm trong toàn bộ giai đoạn theo dõi — "
        "phản ánh hành vi thanh toán trong dữ liệu hiện có."
    ),
    "avg_delay_6m": (
        "Số ngày chậm thanh toán trung bình trong các kỳ gần đây — "
        "dựa trên dữ liệu hiện có."
    ),
}

# Replaces "6 tháng" labels when available_months < 6
_VSHORT_DISPLAY = {
    "late_ratio_6m":  "Tỷ lệ trễ hạn trong các kỳ gần đây",
    "avg_delay_6m":   "Số ngày trễ trung bình các kỳ gần đây",
    "collection_ratio_3m":    "Tỷ lệ thu hồi công nợ gần đây",
    "overdue_amt_3m":         "Dư nợ quá hạn gần đây",
    "total_invoiced_3m":      "Tổng giá trị hóa đơn gần đây",
    "outstanding_growth_3m":  "Dư nợ tăng các kỳ gần đây",
}
_VSHORT_LABEL_VI = {
    "late_ratio_6m":  "Tỷ lệ trễ hạn các kỳ gần đây",
    "avg_delay_6m":   "Số ngày trễ TB gần đây",
    "collection_ratio_3m":    "Tỷ lệ thu hồi gần đây",
    "overdue_amt_3m":         "Dư nợ quá hạn gần đây",
    "total_invoiced_3m":      "Tổng hóa đơn gần đây",
    "outstanding_growth_3m":  "Dư nợ tăng gần đây",
}
_VSHORT_EXPLANATION = {
    "late_ratio_6m": (
        "Tỷ lệ trễ hạn trong các kỳ gần đây — dựa trên dữ liệu hiện có."
    ),
    "avg_delay_6m": (
        "Số ngày chậm thanh toán trung bình trong các kỳ gần đây."
    ),
    "collection_ratio_3m": (
        "Tỷ lệ thu hồi công nợ trong các kỳ gần đây — càng thấp càng đáng lo ngại."
    ),
    "overdue_amt_3m": (
        "Tổng giá trị dư nợ quá hạn trong các kỳ gần đây."
    ),
    "total_invoiced_3m": (
        "Tổng giá trị hóa đơn gần đây — ảnh hưởng đến mức phơi nhiễm rủi ro."
    ),
    "outstanding_growth_3m": (
        "Tốc độ tăng dư nợ quá hạn trong các kỳ gần đây."
    ),
}


# ─── Data coverage detection ─────────────────────────────────────────────────

def detect_data_coverage(df: pd.DataFrame) -> dict:
    """
    Detect the actual month span available in a mart snapshot DataFrame.

    Detection priority:
      1. snapshot_date column → parse YYYY-MM, count distinct months
      2. month column         → parse YYYY-MM, count distinct months
      3. Fallback             → available_months = 1

    Emits [TRACE_DATA_COVERAGE] to stdout.

    Returns:
        available_months      int    number of distinct months detected
        available_start_period str   earliest month "YYYY-MM" or ""
        available_end_period  str   latest month "YYYY-MM" or ""
        coverage_label        str   human-readable description
    """
    available_months = 1
    start_period: str = ""
    end_period:   str = ""

    if df is None or df.empty:
        return _coverage_result(1, "", "")

    # ── Try snapshot_date ────────────────────────────────────────────────────
    months_series: Optional[pd.Series] = None

    if "snapshot_date" in df.columns:
        parsed = pd.to_datetime(df["snapshot_date"], errors="coerce").dropna()
        if not parsed.empty:
            months_series = parsed.dt.to_period("M").astype(str)

    # ── Try month column ──────────────────────────────────────────────────────
    if months_series is None and "month" in df.columns:
        raw_month = df["month"].astype(str).str.strip()
        # Filter out sentinel placeholders set by _normalize_mart_dataframe
        valid_mask = raw_month.str.match(r"^\d{4}-\d{2}$")
        valid = raw_month[valid_mask]
        if not valid.empty:
            months_series = valid

    if months_series is not None:
        unique_months = sorted(months_series.unique())
        available_months = len(unique_months)
        if unique_months:
            start_period = unique_months[0]
            end_period   = unique_months[-1]

    return _coverage_result(available_months, start_period, end_period)


def _coverage_result(months: int, start: str, end: str) -> dict:
    if months >= _LONG_WINDOW_THRESHOLD:
        label = f"{months} tháng ({start} – {end})" if start else f"{months} tháng"
    elif months >= _MID_WINDOW_THRESHOLD:
        period = f"{start} – {end}" if start else "các kỳ gần đây"
        label = f"{months} tháng ({period}) — phân tích ngắn hạn"
    else:
        period = f"{start} – {end}" if start else "dữ liệu hiện có"
        label = f"{months} tháng ({period}) — dữ liệu giới hạn"

    print(
        f"[TRACE_DATA_COVERAGE] months={months} start={start!r} end={end!r} coverage_label={label!r}",
        flush=True,
    )
    logger.debug(
        "[TRACE_DATA_COVERAGE] months=%d start=%s end=%s label=%s",
        months, start, end, label,
    )

    return {
        "available_months":       months,
        "available_start_period": start,
        "available_end_period":   end,
        "coverage_label":         label,
    }


# ─── Time-window label resolution ────────────────────────────────────────────

def get_time_window_label(feature_name: str, available_months: int) -> dict:
    """
    Return coverage-aware display/label_vi/explanation for one feature.

    When available_months < 18, long-window labels ("12 tháng") are replaced
    with safe alternatives ("trong dữ liệu hiện có").

    Returns dict with keys: display, label_vi, explanation
    (matches the three _FEATURE_* dicts in early_warning_model_service).
    """
    # Import base labels lazily to avoid circular dependency at module load
    from services.early_warning_model_service import (  # type: ignore[import]
        _FEATURE_DISPLAY,
        _FEATURE_LABEL_VI,
        _FEATURE_EXPLANATION,
    )

    display     = _FEATURE_DISPLAY.get(feature_name, feature_name)
    label_vi    = _FEATURE_LABEL_VI.get(feature_name, feature_name)
    explanation = _FEATURE_EXPLANATION.get(feature_name, "")

    # Very short coverage: also replace 6m labels
    if available_months < _MID_WINDOW_THRESHOLD:
        display     = _VSHORT_DISPLAY.get(feature_name, display)
        label_vi    = _VSHORT_LABEL_VI.get(feature_name, label_vi)
        explanation = _VSHORT_EXPLANATION.get(feature_name, explanation)
        # 12m labels also get replaced (include short-window override)
        display     = _SHORT_DISPLAY.get(feature_name, display)
        label_vi    = _SHORT_LABEL_VI.get(feature_name, label_vi)
        explanation = _SHORT_EXPLANATION.get(feature_name, explanation)

    elif available_months < _LONG_WINDOW_THRESHOLD:
        # Short coverage: replace 12m labels only
        display     = _SHORT_DISPLAY.get(feature_name, display)
        label_vi    = _SHORT_LABEL_VI.get(feature_name, label_vi)
        explanation = _SHORT_EXPLANATION.get(feature_name, explanation)

    return {"display": display, "label_vi": label_vi, "explanation": explanation}


def get_dynamic_feature_labels(
    available_months: int,
) -> Tuple[Dict[str, str], Dict[str, str], Dict[str, str]]:
    """
    Return (display_dict, label_vi_dict, explanation_dict) adjusted for coverage.

    These replace _FEATURE_DISPLAY, _FEATURE_LABEL_VI, _FEATURE_EXPLANATION when
    the actual data coverage is known.  Static labels are used as baseline and
    only the long-window entries are overridden.
    """
    from services.early_warning_model_service import (  # type: ignore[import]
        _FEATURE_DISPLAY,
        _FEATURE_LABEL_VI,
        _FEATURE_EXPLANATION,
        MODEL_FEATURES,
    )

    display_out:  Dict[str, str] = dict(_FEATURE_DISPLAY)
    label_vi_out: Dict[str, str] = dict(_FEATURE_LABEL_VI)
    expl_out:     Dict[str, str] = dict(_FEATURE_EXPLANATION)

    if available_months < _LONG_WINDOW_THRESHOLD:
        display_out.update(_SHORT_DISPLAY)
        label_vi_out.update(_SHORT_LABEL_VI)
        expl_out.update(_SHORT_EXPLANATION)

    if available_months < _MID_WINDOW_THRESHOLD:
        display_out.update(_VSHORT_DISPLAY)
        label_vi_out.update(_VSHORT_LABEL_VI)
        expl_out.update(_VSHORT_EXPLANATION)

    return display_out, label_vi_out, expl_out


# ─── Coverage note for UI / Copilot ──────────────────────────────────────────

def build_coverage_disclaimer(available_months: int, coverage_label: str) -> Optional[str]:
    """
    Return a short Vietnamese disclaimer sentence when coverage is limited.
    Returns None when coverage is sufficient (>= 18 months).
    """
    if available_months >= _LONG_WINDOW_THRESHOLD:
        return None
    if available_months < _MID_WINDOW_THRESHOLD:
        return (
            f"Lưu ý: Phân tích dựa trên {coverage_label}. "
            "Các chỉ tiêu dài hạn sử dụng dữ liệu hiện có thay vì lịch sử đầy đủ."
        )
    return (
        f"Lưu ý: Phân tích dựa trên {coverage_label}. "
        "Một số chỉ tiêu dài hạn sử dụng dữ liệu hiện có."
    )

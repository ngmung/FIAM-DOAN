"""
app/services/early_warning_model_service.py

Early Warning ML Inference Service
===================================

Loads the trained XGBoost model (models/early_warning_30d.pkl) and scores
a mart snapshot DataFrame for 30-day overdue risk.

Public API:

    load_early_warning_model()   -> (model, meta) | (None, None)
    is_early_warning_model_available() -> bool
    predict_early_warning(df)    -> List[dict]

Each result dict:
    {
        "customer_id":           str,
        "customer_name":         str,
        "probability_30d":       float,   # 0–100
        "warning_band":          str,     # "high" | "medium" | "low"
        "top_contributing_factors": list[str],
        "source":                str,     # "ml_model"
    }

Warning bands:
    >= 80  → "high"
    >= 50  → "medium"
    < 50   → "low"

Feature mapping:
    The model was trained on gold_features_invoices columns.
    At inference time these are approximated from the mart snapshot.
    See _build_feature_vector() for the exact mapping.

Explainability:
    SHAP TreeExplainer used when available (shap >= 0.40).
    Falls back to XGBoost feature_importances_ weighted by feature value.
"""

import json
import logging
import pickle
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Import calibration lazily inside functions to avoid circular imports at module load.

import numpy as np
import pandas as pd

# Ensure calibration wrapper classes are importable when unpickling saved models.
_svc_root = Path(__file__).resolve().parents[2]
if str(_svc_root) not in sys.path:
    sys.path.insert(0, str(_svc_root))
try:
    import src.ml.calibration_wrappers as _cal_wrappers  # noqa: F401
except ImportError:
    _cal_wrappers = None  # type: ignore

logger = logging.getLogger(__name__)

# ─── Paths ───────────────────────────────────────────────────────────────────

_ROOT                  = Path(__file__).resolve().parents[2]
_MODEL_PATH            = _ROOT / "models" / "early_warning_30d.pkl"
_META_PATH             = _ROOT / "models" / "early_warning_30d_meta.json"
_CALIBRATED_MODEL_PATH = _ROOT / "models" / "early_warning_30d_calibrated.pkl"
_CALIBRATED_META_PATH  = _ROOT / "models" / "early_warning_30d_calibrated_meta.json"

# ─── Feature list (must match training) ──────────────────────────────────────

MODEL_FEATURES: List[str] = [
    "late_ratio_1m",
    "late_ratio_3m",
    "late_ratio_6m",
    "late_ratio_12m",
    "avg_delay_3m",
    "avg_delay_6m",
    "collection_ratio_3m",
    "overdue_amt_3m",
    "total_invoiced_3m",
    "trend_late_1m_vs_3m",
    "invoice_count",
    "outstanding_to_sales_ratio",
    "delay_acceleration",
    "outstanding_growth_3m",
    "collection_deterioration_score",
    "payment_velocity",
]

# Human-readable names for SHAP/importance output
_FEATURE_DISPLAY: Dict[str, str] = {
    "late_ratio_1m":                  "Tỷ lệ trễ hạn tháng hiện tại",
    "late_ratio_3m":                  "Tỷ lệ trễ hạn trung bình 3 tháng",
    "late_ratio_6m":                  "Tỷ lệ trễ hạn trung bình 6 tháng",
    "late_ratio_12m":                 "Tỷ lệ trễ hạn trung bình 12 tháng",
    "avg_delay_3m":                   "Số ngày chậm thanh toán trung bình (3 tháng)",
    "avg_delay_6m":                   "Số ngày chậm thanh toán trung bình (6 tháng)",
    "collection_ratio_3m":            "Tỷ lệ thu hồi công nợ (3 tháng)",
    "overdue_amt_3m":                 "Dư nợ quá hạn (3 tháng)",
    "total_invoiced_3m":              "Tổng giá trị hóa đơn (3 tháng)",
    "trend_late_1m_vs_3m":            "Xu hướng tăng tỷ lệ trễ (1 tháng vs 3 tháng)",
    "invoice_count":                  "Số lượng hóa đơn",
    "outstanding_to_sales_ratio":     "Tỷ lệ dư nợ/doanh thu",
    "delay_acceleration":             "Tốc độ tăng ngày trễ hạn",
    "outstanding_growth_3m":          "Tốc độ tăng dư nợ quá hạn (3 tháng)",
    "collection_deterioration_score": "Điểm suy giảm thu hồi",
    "payment_velocity":               "Tốc độ thay đổi khả năng thanh toán",
}

# Short business-friendly UI labels (for explainability card)
_FEATURE_LABEL_VI: Dict[str, str] = {
    "late_ratio_1m":                  "Tỷ lệ trễ hạn tháng gần nhất",
    "late_ratio_3m":                  "Tỷ lệ trễ hạn TB 3 tháng",
    "late_ratio_6m":                  "Tỷ lệ trễ hạn TB 6 tháng",
    "late_ratio_12m":                 "Tỷ lệ trễ hạn TB 12 tháng",
    "avg_delay_3m":                   "Số ngày trễ trung bình 3 tháng",
    "avg_delay_6m":                   "Số ngày trễ trung bình 6 tháng",
    "collection_ratio_3m":            "Tỷ lệ thu hồi 3 tháng",
    "overdue_amt_3m":                 "Dư nợ quá hạn 3 tháng",
    "total_invoiced_3m":              "Tổng hóa đơn 3 tháng",
    "trend_late_1m_vs_3m":            "Xu hướng trễ hạn",
    "invoice_count":                  "Số lượng hóa đơn",
    "outstanding_to_sales_ratio":     "Tỷ lệ dư nợ/doanh thu",
    "delay_acceleration":             "Tốc độ tăng trễ hạn",
    "outstanding_growth_3m":          "Dư nợ tăng trong 3 tháng",
    "collection_deterioration_score": "Xu hướng thu hồi giảm",
    "payment_velocity":               "Tốc độ thanh toán",
}

# One-sentence explanations for each feature
_FEATURE_EXPLANATION: Dict[str, str] = {
    "late_ratio_1m":                  "Tỷ lệ khoản thanh toán trễ hạn trong tháng gần nhất — chỉ số nhạy nhất với thay đổi hành vi thanh toán.",
    "late_ratio_3m":                  "Tỷ lệ trễ hạn trung bình 3 tháng gần đây — phản ánh xu hướng ngắn hạn.",
    "late_ratio_6m":                  "Tỷ lệ trễ hạn trung bình 6 tháng — phản ánh hành vi thanh toán trung hạn.",
    "late_ratio_12m":                 "Tỷ lệ trễ hạn trung bình 12 tháng — phản ánh xu hướng thanh toán dài hạn.",
    "avg_delay_3m":                   "Số ngày chậm thanh toán trung bình trong 3 tháng gần đây.",
    "avg_delay_6m":                   "Số ngày chậm thanh toán trung bình trong 6 tháng.",
    "collection_ratio_3m":            "Tỷ lệ thu hồi công nợ trong 3 tháng — càng thấp càng đáng lo ngại.",
    "overdue_amt_3m":                 "Tổng giá trị dư nợ quá hạn phát sinh trong 3 tháng gần đây.",
    "total_invoiced_3m":              "Tổng giá trị hóa đơn phát hành trong 3 tháng — ảnh hưởng đến mức phơi nhiễm rủi ro.",
    "trend_late_1m_vs_3m":            "So sánh tỷ lệ trễ tháng này với trung bình 3 tháng — xu hướng tăng là dấu hiệu xấu.",
    "invoice_count":                  "Số lượng hóa đơn phát sinh — giao dịch nhiều tăng khả năng phát sinh trễ hạn.",
    "outstanding_to_sales_ratio":     "Tỷ lệ dư nợ so với doanh thu — cao có thể cho thấy khó khăn thanh toán.",
    "delay_acceleration":             "Tốc độ gia tăng số ngày trễ hạn — tăng nhanh là dấu hiệu nguy hiểm sớm.",
    "outstanding_growth_3m":          "Tốc độ tăng trưởng dư nợ quá hạn trong 3 tháng gần đây.",
    "collection_deterioration_score": "Điểm phản ánh xu hướng thu hồi công nợ đang suy giảm theo thời gian.",
    "payment_velocity":               "Tốc độ thay đổi hành vi thanh toán — giảm là dấu hiệu thanh khoản suy yếu.",
}

# ─── SHAP support ────────────────────────────────────────────────────────────

try:
    import shap as _shap_lib
    _SHAP_AVAILABLE = True
except ImportError:  # pragma: no cover
    _SHAP_AVAILABLE = False

# ─── Model cache ─────────────────────────────────────────────────────────────

_model_cache: Optional[object] = None
_meta_cache:  Optional[dict]   = None
_model_mtime: Optional[float]  = None

_calibrated_model_cache: Optional[object] = None
_calibrated_meta_cache:  Optional[dict]   = None
_calibrated_mtime:       Optional[float]  = None

_shap_explainer_cache: Optional[Any] = None


def _path_mtime(p: Path) -> Optional[float]:
    try:
        return p.stat().st_mtime if p.exists() else None
    except OSError:
        return None


def load_early_warning_model() -> Tuple[Optional[object], Optional[dict]]:
    """
    Load (or return cached) model and metadata.
    Invalidates cache when file mtime changes.
    Returns (None, None) if model file is missing.
    """
    global _model_cache, _meta_cache, _model_mtime, _shap_explainer_cache

    current_mtime = _path_mtime(_MODEL_PATH)
    if current_mtime is None:
        return None, None

    if _model_cache is not None and _model_mtime == current_mtime:
        return _model_cache, _meta_cache

    try:
        with open(_MODEL_PATH, "rb") as f:
            _model_cache = pickle.load(f)

        _meta_cache = {}
        if _META_PATH.exists():
            with open(_META_PATH, "r", encoding="utf-8") as f:
                _meta_cache = json.load(f)

        _model_mtime = current_mtime
        _shap_explainer_cache = None  # reset on model reload
        print(
            f"[TRACE_EARLY_WARNING_MODEL] Model loaded: {_MODEL_PATH.name} "
            f"(mtime={current_mtime:.0f})",
            flush=True,
        )
        logger.info("[TRACE_EARLY_WARNING_MODEL] loaded %s", _MODEL_PATH.name)

    except Exception as exc:
        print(f"[TRACE_EARLY_WARNING_MODEL] Load failed: {exc}", flush=True)
        logger.warning("[TRACE_EARLY_WARNING_MODEL] load failed: %s", exc)
        _model_cache = None
        _meta_cache  = None

    return _model_cache, _meta_cache


def is_early_warning_model_available() -> bool:
    """True if the trained model file exists on disk."""
    return _MODEL_PATH.exists()


def is_calibrated_model_available() -> bool:
    """True if a calibrated model exists AND its metadata reports is_well_calibrated=True."""
    if not _CALIBRATED_MODEL_PATH.exists():
        return False
    try:
        if _CALIBRATED_META_PATH.exists():
            with open(_CALIBRATED_META_PATH, "r", encoding="utf-8") as f:
                meta = json.load(f)
            return bool(meta.get("is_well_calibrated", False))
    except Exception:
        pass
    return False


def load_calibrated_model() -> Tuple[Optional[object], Optional[dict]]:
    """
    Load (or return cached) calibrated model.
    Falls back to (None, None) when file is missing.
    """
    global _calibrated_model_cache, _calibrated_meta_cache, _calibrated_mtime

    current_mtime = _path_mtime(_CALIBRATED_MODEL_PATH)
    if current_mtime is None:
        return None, None

    if _calibrated_model_cache is not None and _calibrated_mtime == current_mtime:
        return _calibrated_model_cache, _calibrated_meta_cache

    try:
        with open(_CALIBRATED_MODEL_PATH, "rb") as f:
            _calibrated_model_cache = pickle.load(f)

        _calibrated_meta_cache = {}
        if _CALIBRATED_META_PATH.exists():
            with open(_CALIBRATED_META_PATH, "r", encoding="utf-8") as f:
                _calibrated_meta_cache = json.load(f)

        _calibrated_mtime = current_mtime
        print(
            f"[TRACE_EARLY_WARNING_MODEL] Calibrated model loaded: "
            f"{_CALIBRATED_MODEL_PATH.name} "
            f"(method={_calibrated_meta_cache.get('calibration_method', '?')}, "
            f"calibrated={_calibrated_meta_cache.get('is_well_calibrated', '?')})",
            flush=True,
        )
    except Exception as exc:
        print(f"[TRACE_EARLY_WARNING_MODEL] Calibrated model load failed: {exc}", flush=True)
        _calibrated_model_cache = None
        _calibrated_meta_cache  = None

    return _calibrated_model_cache, _calibrated_meta_cache


def get_probability_label() -> str:
    """
    [TRACE_CALIBRATION] Return the correct Vietnamese label for the probability field.

    Policy (Phase 6 — Copilot Safety):
      - Calibrated model available AND is_well_calibrated=True
        → "Xác suất phát sinh quá hạn"
      - Otherwise
        → "mức cảnh báo nội bộ"
    """
    if is_calibrated_model_available():
        return "Xác suất phát sinh quá hạn"
    return "mức cảnh báo nội bộ"


# ─── Feature mapping ─────────────────────────────────────────────────────────

def _safe_get(row: pd.Series, col: str, default: float = 0.0) -> float:
    val = row.get(col, default)
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return default
    try:
        v = float(val)
        return default if not np.isfinite(v) else v
    except (TypeError, ValueError):
        return default


def _build_feature_vector(row: pd.Series) -> Dict[str, float]:
    """
    Map a single mart snapshot row to the model's feature space.

    Mart columns            → Model features
    ─────────────────────────────────────────
    risk_probability        → late_ratio_1m / _3m / _6m / _12m
    avg_delay_days          → avg_delay_3m / avg_delay_6m
    1 - risk_probability    → collection_ratio_3m
    outstanding (if overdue)→ overdue_amt_3m
    cumulative_sales / 3    → total_invoiced_3m
    risk_probability * delay→ collection_deterioration_score
    0.0                     → trend_late_1m_vs_3m (single snapshot)
    10                      → invoice_count (unknown, use typical)
    """
    risk_prob     = _safe_get(row, "risk_probability",             0.0)
    risk_score    = _safe_get(row, "risk_score_100",               0.0) / 100.0
    delay_days    = _safe_get(row, "aging_days_since_last_payment",0.0)
    avg_delay     = _safe_get(row, "avg_delay_days",               0.0)
    outstanding   = _safe_get(row, "outstanding",                  0.0)
    cum_sales     = _safe_get(row, "cumulative_sales",             0.0)
    cum_payment   = _safe_get(row, "cumulative_payment",           0.0)
    col_gap       = _safe_get(row, "collection_gap",               0.0)

    # Use the stronger of risk_probability and risk_score as the base signal
    base_prob = max(risk_prob, risk_score)
    base_prob = min(base_prob, 1.0)

    # Approximate late ratio windows from single-snapshot risk probability
    late_ratio_1m  = base_prob
    late_ratio_3m  = base_prob * 0.90
    late_ratio_6m  = base_prob * 0.80
    late_ratio_12m = base_prob * 0.70

    # Payment delay
    effective_delay = delay_days if 0 < delay_days < 9999 else avg_delay
    avg_delay_3m = effective_delay
    avg_delay_6m = effective_delay

    collection_ratio = max(0.0, 1.0 - base_prob)

    # Overdue amount: outstanding is overdue if delay_days > 30
    is_overdue       = delay_days > 30 if 0 < delay_days < 9999 else False
    overdue_amt_3m   = outstanding if is_overdue else 0.0

    # Invoiced proxy: 3-month average from cumulative_sales
    if cum_sales > 0:
        total_invoiced_3m = cum_sales / 12.0   # rough: 1/12 of annual
    else:
        total_invoiced_3m = max(outstanding, 1.0) / max(base_prob, 0.01)

    # Derived features
    outstanding_to_sales_ratio = (
        overdue_amt_3m / max(total_invoiced_3m, 1.0)
    )
    delay_acceleration             = 0.0  # unknown trend from single snapshot
    outstanding_growth_3m          = 0.0  # unknown growth from single snapshot
    collection_deterioration_score = min(
        (1.0 - collection_ratio) * max(effective_delay / 30.0, 0.0), 3.0
    )
    payment_velocity               = 0.0  # unknown from single snapshot

    return {
        "late_ratio_1m":                  float(np.clip(late_ratio_1m, 0, 1)),
        "late_ratio_3m":                  float(np.clip(late_ratio_3m, 0, 1)),
        "late_ratio_6m":                  float(np.clip(late_ratio_6m, 0, 1)),
        "late_ratio_12m":                 float(np.clip(late_ratio_12m, 0, 1)),
        "avg_delay_3m":                   float(np.clip(avg_delay_3m, 0, 365)),
        "avg_delay_6m":                   float(np.clip(avg_delay_6m, 0, 365)),
        "collection_ratio_3m":            float(np.clip(collection_ratio, 0, 1)),
        "overdue_amt_3m":                 float(max(overdue_amt_3m, 0)),
        "total_invoiced_3m":              float(max(total_invoiced_3m, 0)),
        "trend_late_1m_vs_3m":            float(delay_acceleration),
        "invoice_count":                  10.0,
        "outstanding_to_sales_ratio":     float(np.clip(outstanding_to_sales_ratio, 0, 5)),
        "delay_acceleration":             float(np.clip(delay_acceleration, -90, 90)),
        "outstanding_growth_3m":          float(np.clip(outstanding_growth_3m, -5, 10)),
        "collection_deterioration_score": float(np.clip(collection_deterioration_score, 0, 3)),
        "payment_velocity":               float(np.clip(payment_velocity, -1, 1)),
    }


def _build_feature_matrix(df: pd.DataFrame) -> pd.DataFrame:
    """Convert mart snapshot DataFrame → model feature matrix (n × len(MODEL_FEATURES))."""
    rows = []
    for _, row in df.iterrows():
        rows.append(_build_feature_vector(row))
    X = pd.DataFrame(rows, columns=MODEL_FEATURES)
    X = X.replace([np.inf, -np.inf], 0.0).fillna(0.0)
    return X


# ─── SHAP explanations ───────────────────────────────────────────────────────

def _get_shap_explainer(model: object, X_background: pd.DataFrame) -> Optional[Any]:
    """Create or return cached SHAP TreeExplainer."""
    global _shap_explainer_cache
    if not _SHAP_AVAILABLE:
        return None
    if _shap_explainer_cache is not None:
        return _shap_explainer_cache
    try:
        # Get the underlying tree estimator for SHAP
        base = model
        if hasattr(model, "_base"):           # _IsotonicCalibrated / _PlattCalibrated
            base = model._base
        elif hasattr(model, "calibrated_classifiers_"):
            base = model.calibrated_classifiers_[0].estimator
        elif hasattr(model, "base_estimator"):
            base = model.base_estimator
        _shap_explainer_cache = _shap_lib.TreeExplainer(base, X_background)
        print("[TRACE_EARLY_WARNING_SHAP] TreeExplainer created.", flush=True)
        logger.info("[TRACE_EARLY_WARNING_SHAP] TreeExplainer created")
    except Exception as exc:
        print(f"[TRACE_EARLY_WARNING_SHAP] TreeExplainer failed: {exc}", flush=True)
        logger.warning("[TRACE_EARLY_WARNING_SHAP] explainer failed: %s", exc)
        _shap_explainer_cache = None
    return _shap_explainer_cache


def _shap_top_factors(
    model: object,
    X: pd.DataFrame,
    row_idx: int,
    n_top: int = 3,
    available_months: int = 999,
) -> List[str]:
    """
    Return top N human-readable contributing factor strings for one prediction.
    Uses SHAP values when available, falls back to feature-importance × feature-value.
    Labels are adjusted for actual data coverage via available_months.
    """
    print("[TRACE_EARLY_WARNING_SHAP] Computing SHAP values...", flush=True)
    logger.info("[TRACE_EARLY_WARNING_SHAP] computing for row_idx=%d", row_idx)

    try:
        from services.data_coverage import get_dynamic_feature_labels as _dyn_labels
        _display, _, _ = _dyn_labels(available_months)
    except ImportError:
        _display = _FEATURE_DISPLAY

    try:
        explainer = _get_shap_explainer(model, X.head(100))
        if explainer is not None:
            shap_values = explainer.shap_values(X.iloc[[row_idx]])
            # shap_values shape: (1, n_features) for binary classification
            if isinstance(shap_values, list):
                sv = np.array(shap_values[1]).flatten()
            else:
                sv = np.array(shap_values).flatten()

            top_idx = np.argsort(np.abs(sv))[::-1][:n_top]
            factors = []
            for i in top_idx:
                fname = MODEL_FEATURES[i]
                shap_val = float(sv[i])
                display  = _display.get(fname, fname)
                direction = "tăng" if shap_val > 0 else "giảm"
                factors.append(f"{display} ({direction})")
            return factors
    except Exception as exc:
        print(f"[TRACE_EARLY_WARNING_SHAP] SHAP computation failed: {exc}", flush=True)
        logger.warning("[TRACE_EARLY_WARNING_SHAP] failed: %s", exc)

    # Fallback: feature importance × |feature value|
    return _importance_top_factors(model, X, row_idx, n_top, available_months)


def _importance_top_factors(
    model: object,
    X: pd.DataFrame,
    row_idx: int,
    n_top: int = 3,
    available_months: int = 999,
) -> List[str]:
    """Feature-importance × |value| fallback when SHAP is unavailable."""
    try:
        from services.data_coverage import get_dynamic_feature_labels as _dyn_labels
        _display, _, _ = _dyn_labels(available_months)
    except ImportError:
        _display = _FEATURE_DISPLAY

    try:
        base = model
        if hasattr(model, "_base"):           # _IsotonicCalibrated / _PlattCalibrated
            base = model._base
        elif hasattr(model, "calibrated_classifiers_"):
            base = model.calibrated_classifiers_[0].estimator
        elif hasattr(model, "base_estimator"):
            base = model.base_estimator
        elif hasattr(model, "estimator"):
            base = model.estimator

        if hasattr(base, "feature_importances_"):
            imp = np.array(base.feature_importances_, dtype=np.float64)
            vals = np.abs(X.iloc[row_idx].values.astype(np.float64))
            combined = imp * vals
        else:
            # Fallback to raw feature values as proxy
            combined = np.abs(X.iloc[row_idx].values.astype(np.float64))

        top_idx = np.argsort(combined)[::-1][:n_top]
        factors = []
        for i in top_idx:
            fname   = MODEL_FEATURES[i]
            display = _display.get(fname, fname)
            fval    = float(X.iloc[row_idx, i])
            if fval > 0:
                factors.append(f"{display} (ở mức cao)")
            else:
                factors.append(f"{display} (tác động thấp)")
        return factors
    except Exception as exc:
        logger.warning("[TRACE_EARLY_WARNING_SHAP] importance fallback failed: %s", exc)
        return ["Không thể xác định yếu tố đóng góp"]


def _get_base_model(model: object) -> object:
    """Unwrap calibrated wrappers to get the underlying tree estimator."""
    base = model
    if hasattr(model, "_base"):
        base = model._base
    elif hasattr(model, "calibrated_classifiers_"):
        base = model.calibrated_classifiers_[0].estimator
    elif hasattr(model, "base_estimator"):
        base = model.base_estimator
    elif hasattr(model, "estimator"):
        base = model.estimator
    return base


def _shap_factors_rich(
    model: object,
    X: pd.DataFrame,
    row_idx: int,
    n_top: int = 5,
    available_months: int = 999,
) -> Tuple[List[dict], bool]:
    """
    Return (factors_rich, used_shap).

    Each factor dict:
        feature          str   — raw feature name (internal)
        label_vi         str   — short Vietnamese business label
        impact_direction str   — "increase" | "decrease"
        impact_value     float — raw SHAP value (or importance×value proxy)
        contribution_pct float — % of total absolute impact
        explanation      str   — one-sentence explanation

    Labels are adjusted for actual data coverage via available_months.
    """
    print("[TRACE_EARLY_WARNING_SHAP_UI] Computing rich SHAP factors...", flush=True)
    logger.info("[TRACE_EARLY_WARNING_SHAP_UI] computing rich factors for row_idx=%d", row_idx)

    try:
        from services.data_coverage import get_dynamic_feature_labels as _dyn_labels
        _display, _label_vi, _explanation = _dyn_labels(available_months)
    except ImportError:
        _display, _label_vi, _explanation = _FEATURE_DISPLAY, _FEATURE_LABEL_VI, _FEATURE_EXPLANATION

    # ── SHAP path ─────────────────────────────────────────────────────────────
    try:
        explainer = _get_shap_explainer(model, X.head(100))
        if explainer is not None:
            shap_values = explainer.shap_values(X.iloc[[row_idx]])
            if isinstance(shap_values, list):
                sv = np.array(shap_values[1]).flatten()
            else:
                sv = np.array(shap_values).flatten()

            total_abs = float(np.sum(np.abs(sv))) or 1.0
            top_idx = np.argsort(np.abs(sv))[::-1][:n_top]
            factors: List[dict] = []
            for i in top_idx:
                fname    = MODEL_FEATURES[i]
                shap_val = float(sv[i])
                factors.append({
                    "feature":          fname,
                    "label_vi":         _label_vi.get(fname, _display.get(fname, fname)),
                    "impact_direction": "increase" if shap_val >= 0 else "decrease",
                    "impact_value":     round(shap_val, 4),
                    "contribution_pct": round(abs(shap_val) / total_abs * 100, 1),
                    "explanation":      _explanation.get(fname, ""),
                })
            print(
                f"[TRACE_EXPLAINABILITY_FACTORS] shap=True n={len(factors)} "
                f"top_feature={factors[0]['feature'] if factors else 'none'}",
                flush=True,
            )
            logger.info("[TRACE_EXPLAINABILITY_FACTORS] shap=True n=%d", len(factors))
            return factors, True
    except Exception as exc:
        print(f"[TRACE_EARLY_WARNING_SHAP_UI] SHAP rich failed: {exc}", flush=True)
        logger.warning("[TRACE_EARLY_WARNING_SHAP_UI] shap rich failed: %s", exc)

    # ── Importance × value fallback ────────────────────────────────────────────
    try:
        base = _get_base_model(model)
        if hasattr(base, "feature_importances_"):
            imp  = np.array(base.feature_importances_, dtype=np.float64)
            fval = X.iloc[row_idx].values.astype(np.float64)
            combined = imp * np.abs(fval)
        else:
            fval     = X.iloc[row_idx].values.astype(np.float64)
            combined = np.abs(fval)

        total_abs = float(np.sum(combined)) or 1.0
        top_idx   = np.argsort(combined)[::-1][:n_top]
        factors   = []
        for i in top_idx:
            fname = MODEL_FEATURES[i]
            v     = float(fval[i])
            factors.append({
                "feature":          fname,
                "label_vi":         _label_vi.get(fname, _display.get(fname, fname)),
                "impact_direction": "increase" if v >= 0 else "decrease",
                "impact_value":     round(float(combined[i]), 4),
                "contribution_pct": round(combined[i] / total_abs * 100, 1),
                "explanation":      _explanation.get(fname, ""),
            })
        print(
            f"[TRACE_EXPLAINABILITY_FACTORS] shap=False(importance) n={len(factors)}",
            flush=True,
        )
        logger.info("[TRACE_EXPLAINABILITY_FACTORS] shap=False(importance) n=%d", len(factors))
        return factors, False
    except Exception as exc:
        logger.warning("[TRACE_EARLY_WARNING_SHAP_UI] importance fallback failed: %s", exc)
        return [], False


def _recommended_actions_from_factors(factors: List[dict], is_calibrated: bool) -> List[str]:
    """Generate recommended actions based on top contributing factors."""
    actions: List[str] = []
    feature_set = {f["feature"] for f in factors}
    increasing  = {f["feature"] for f in factors if f["impact_direction"] == "increase"}

    if {"delay_acceleration", "avg_delay_3m", "avg_delay_6m"} & increasing:
        actions.append("Liên hệ xác nhận kế hoạch thanh toán trong 48h")
    if {"late_ratio_1m", "late_ratio_3m"} & increasing:
        actions.append("Theo dõi sát lịch thanh toán kỳ tiếp theo")
    if {"outstanding_growth_3m", "overdue_amt_3m"} & increasing:
        actions.append("Hạn chế tăng hạn mức bán chịu cho đến khi dư nợ giảm")
    if {"collection_deterioration_score", "collection_ratio_3m"} & feature_set:
        actions.append("Ưu tiên thu hồi các khoản công nợ lớn nhất trước")
    if {"payment_velocity"} & feature_set:
        actions.append("Đánh giá lại điều khoản thanh toán trong hợp đồng")

    if not actions:
        actions.append("Theo dõi lịch thanh toán và duy trì liên lạc thường xuyên")

    actions.append("Xác nhận kế hoạch thanh toán trước khi phát sinh thêm công nợ mới")
    return actions[:4]


def get_explainability_for_customer(
    df: pd.DataFrame,
    customer_id: str,
    n_top: int = 5,
) -> dict:
    """
    Return full explainability details for a specific customer's early-warning prediction.

    [TRACE_EARLY_WARNING_EXPLAIN_API] emitted on entry.

    Returns dict with:
        customer_id, customer_name, probability_30d, warning_band,
        is_calibrated, probability_label,
        top_contributing_factors: list[dict],
        recommended_actions: list[str],
        shap_available: bool,
        fallback_note: str | None,
    """
    print(
        f"[TRACE_EARLY_WARNING_EXPLAIN_API] customer_id={customer_id} n_top={n_top}",
        flush=True,
    )
    logger.info("[TRACE_EARLY_WARNING_EXPLAIN_API] customer_id=%s n_top=%d", customer_id, n_top)

    if df is None or len(df) == 0:
        return {"error": "Không có dữ liệu mart", "customer_id": customer_id}

    # Resolve customer row
    df_reset = df.reset_index(drop=True)
    mask = pd.Series([False] * len(df_reset))
    if "customer_id" in df_reset.columns:
        mask = mask | (df_reset["customer_id"].astype(str) == str(customer_id))
    if "customer_name" in df_reset.columns:
        mask = mask | (df_reset["customer_name"].astype(str) == str(customer_id))

    if not mask.any():
        return {
            "error":       f"Không tìm thấy khách hàng: {customer_id}",
            "customer_id": customer_id,
        }

    row_idx = int(mask.idxmax())

    # Prefer calibrated model; fall back to raw
    cal_model, cal_meta = load_calibrated_model()
    if cal_model is not None and cal_meta and cal_meta.get("is_well_calibrated"):
        active_model     = cal_model
        using_calibrated = True
    else:
        active_model, _ = load_early_warning_model()
        using_calibrated = False
        if active_model is None:
            return {
                "error":       "Mô hình chưa sẵn sàng",
                "customer_id": customer_id,
            }

    probability_label = (
        "Xác suất phát sinh quá hạn" if using_calibrated else "Mức cảnh báo nội bộ"
    )

    # Detect data coverage so labels can reflect actual available months
    try:
        from services.data_coverage import detect_data_coverage as _detect_cov
        coverage = _detect_cov(df_reset)
    except ImportError:
        coverage = {"available_months": 999, "available_start_period": "", "available_end_period": "", "coverage_label": ""}
    available_months = coverage["available_months"]

    # Build feature matrix and predict for this customer
    X = _build_feature_matrix(df_reset)

    try:
        raw_probs = active_model.predict_proba(X)[:, 1]
        prob_pct  = round(float(np.clip(raw_probs[row_idx], 0, 1)) * 100.0, 1)
    except Exception as exc:
        logger.warning("[TRACE_EARLY_WARNING_EXPLAIN_API] predict failed: %s", exc)
        prob_pct = 0.0

    band = _warning_band(prob_pct)

    # Get rich contributing factors with coverage-aware labels
    factors_rich, shap_used = _shap_factors_rich(
        active_model, X, row_idx, n_top=n_top, available_months=available_months
    )

    fallback_note = None if shap_used else "Giải thích dựa trên các tín hiệu dữ liệu hiện có"

    # Recommended actions
    actions = _recommended_actions_from_factors(factors_rich, using_calibrated)

    row = df_reset.iloc[row_idx]
    cname = str(row.get("customer_name", customer_id) or customer_id)
    cid_out = str(row.get("customer_id", customer_id) or customer_id)

    # ── Calibrate display score using per-customer context ────────────────────
    try:
        from services.risk_score_calibration import (
            calibrate_display_risk_score as _calibrate,
            _classify_customer_type as _ctype,
        )
        _ovd_days = int(float(row.get("aging_days_since_last_payment", 0) or 0))
        if _ovd_days >= 9999:
            _ovd_days = 0
        _ovd_amt  = float(row.get("overdue_debt", 0) or row.get("collection_gap", 0) or 0)
        _out_amt  = float(row.get("outstanding", 0) or row.get("cumulative_outstanding", 0) or 0)
        _ovd_status = "estimated" if _ovd_days > 0 else "known_zero"
        _ctype_val  = _ctype(cname)
        _raw_score  = float(row.get("risk_score_100", 0) or 0)
        _cal = _calibrate(
            model_probability=prob_pct,
            raw_score=_raw_score,
            overdue_status=_ovd_status,
            overdue_days=_ovd_days,
            overdue_amount=_ovd_amt,
            customer_outstanding=_out_amt,
            customer_type=_ctype_val,
            customer_id=cid_out,
        )
        display_score_100  = _cal["display_score_100"]
        display_band       = _cal["display_band"]
        display_label_vi   = _cal["display_label_vi"]
        score_explanation  = _cal["score_explanation"]
        is_extreme_case    = _cal["is_extreme_case"]
    except Exception as _exc:
        logger.warning("[TRACE_RISK_SCORE_CALIBRATION] calibration failed: %s", _exc)
        display_score_100 = min(int(round(prob_pct)), 89)
        display_band      = band
        display_label_vi  = {"high": "Cao", "medium": "Trung bình", "low": "Thấp"}.get(band, band)
        score_explanation = ""
        is_extreme_case   = False

    # ── Collection recommendation engine ─────────────────────────────────────
    collection_recommendation = None
    try:
        from services.collection_recommendation_engine import generate_collection_recommendations as _gen_coll_rec
        _cr_ovd = int(float(row.get("aging_days_since_last_payment", 0) or 0))
        if _cr_ovd >= 9999:
            _cr_ovd = 0
        _cr_amt = float(row.get("overdue_debt", 0) or row.get("collection_gap", 0) or 0)
        _cr_out = float(row.get("outstanding", 0) or row.get("cumulative_outstanding", 0) or 0)
        _cr_status = "estimated" if _cr_ovd > 0 else "known_zero"
        try:
            from services.risk_score_calibration import _classify_customer_type as _cr_ctype
            _cr_type = _cr_ctype(cname)
        except Exception:
            _cr_type = "enterprise"
        _cr_pay_det = any(
            f.get("feature") in {"delay_acceleration", "collection_deterioration_score", "late_ratio_1m"}
            and f.get("impact_direction") == "increase"
            for f in factors_rich
        )
        collection_recommendation = _gen_coll_rec({
            "display_score": display_score_100,
            "overdue_days": _cr_ovd,
            "overdue_amount": _cr_amt,
            "outstanding": _cr_out,
            "customer_type": _cr_type,
            "overdue_status": _cr_status,
            "trend_severity": band,
            "payment_deterioration": _cr_pay_det,
        })
    except Exception as _rec_exc:
        logger.warning("[TRACE_COLLECTION_RECOMMENDATION] engine failed in EW explain: %s", _rec_exc)

    return {
        "customer_id":              cid_out,
        "customer_name":            cname,
        "probability_30d":          prob_pct,
        "display_score_100":        display_score_100,
        "display_label_vi":         display_label_vi,
        "score_explanation":        score_explanation,
        "is_extreme_case":          is_extreme_case,
        "warning_band":             band,
        "warning_band_vn":          _warning_band_vn(band),
        "is_calibrated":            using_calibrated,
        "probability_label":        probability_label,
        "top_contributing_factors": factors_rich,
        "recommended_actions":      actions,
        "collection_recommendation": collection_recommendation,
        "shap_available":           shap_used,
        "fallback_note":            fallback_note,
        "data_coverage":            coverage,
        "source":                   "ml_model",
    }


# ─── Inference ───────────────────────────────────────────────────────────────

def _warning_band(prob_pct: float) -> str:
    """Map 0–100 probability to warning band label."""
    if prob_pct >= 80:
        return "high"
    if prob_pct >= 50:
        return "medium"
    return "low"


def _warning_band_vn(band: str) -> str:
    return {"high": "Cao", "medium": "Trung bình", "low": "Thấp"}.get(band, band)


def predict_early_warning(df: pd.DataFrame) -> List[dict]:
    """
    Score a mart snapshot DataFrame and return per-customer early-warning results.

    Args:
        df: mart snapshot with columns like risk_probability, outstanding,
            aging_days_since_last_payment, avg_delay_days, etc.

    Returns:
        List of dicts ordered by probability_30d descending.
        Empty list if model is unavailable or df is empty.
    """
    print(
        f"[TRACE_EARLY_WARNING_INFERENCE] predict_early_warning called "
        f"n_customers={len(df)}",
        flush=True,
    )
    logger.info(
        "[TRACE_EARLY_WARNING_INFERENCE] n_customers=%d", len(df)
    )

    if df is None or len(df) == 0:
        return []

    # If base model file is absent, clear stale cache and bail out immediately.
    # This also prevents the calibrated model from masking a missing base model.
    if not _MODEL_PATH.exists():
        global _model_cache, _model_mtime
        _model_cache = None
        _model_mtime = None
        print(
            "[TRACE_EARLY_WARNING_INFERENCE] Model not available, returning empty.",
            flush=True,
        )
        return []

    # Prefer calibrated model; fall back to raw model
    cal_model, cal_meta = load_calibrated_model()
    if cal_model is not None and cal_meta and cal_meta.get("is_well_calibrated"):
        active_model = cal_model
        using_calibrated = True
        print("[TRACE_EARLY_WARNING_INFERENCE] Using calibrated model ✓", flush=True)
    else:
        active_model, _ = load_early_warning_model()
        using_calibrated = False
        if active_model is None:
            print(
                "[TRACE_EARLY_WARNING_INFERENCE] Model not available, returning empty.",
                flush=True,
            )
            return []
        print("[TRACE_EARLY_WARNING_INFERENCE] Using raw model (calibrated not available)", flush=True)

    probability_label = "Xác suất phát sinh quá hạn" if using_calibrated else "mức cảnh báo nội bộ"
    print(f"[TRACE_EARLY_WARNING_INFERENCE] probability_label='{probability_label}'", flush=True)

    # Detect data coverage so SHAP labels reflect actual available months
    try:
        from services.data_coverage import detect_data_coverage as _detect_cov
        coverage = _detect_cov(df)
    except ImportError:
        coverage = {"available_months": 999, "available_start_period": "", "available_end_period": "", "coverage_label": ""}
    available_months = coverage["available_months"]

    model = active_model

    # Build feature matrix from mart columns
    X = _build_feature_matrix(df)

    # Predict probabilities
    try:
        raw_probs = model.predict_proba(X)[:, 1]
        raw_probs = np.clip(np.nan_to_num(raw_probs, nan=0.0), 0.0, 1.0)
    except Exception as exc:
        print(f"[TRACE_EARLY_WARNING_INFERENCE] Predict failed: {exc}", flush=True)
        logger.error("[TRACE_EARLY_WARNING_INFERENCE] predict failed: %s", exc)
        return []

    # Identify best-candidate row for SHAP explanation (highest-risk)
    top_idx = int(np.argmax(raw_probs))

    results = []
    df_reset = df.reset_index(drop=True)

    for i, (_, row) in enumerate(df_reset.iterrows()):
        prob_pct = round(float(raw_probs[i]) * 100.0, 1)
        band     = _warning_band(prob_pct)

        # Compute SHAP/importance explanation only for top customer (cost control)
        if i == top_idx:
            factors = _shap_top_factors(model, X, i, n_top=3, available_months=available_months)
        else:
            factors = []

        cid   = str(row.get("customer_id", f"ROW_{i}") or f"ROW_{i}")
        cname = str(row.get("customer_name", cid) or cid)

        results.append({
            "customer_id":              cid,
            "customer_name":            cname,
            "probability_30d":          round(prob_pct, 1),
            "warning_band":             band,
            "warning_band_vn":          _warning_band_vn(band),
            "top_contributing_factors": factors,
            "probability_label":        probability_label,
            "is_calibrated":            using_calibrated,
            "data_coverage":            coverage,
            "source":                   "ml_model",
        })

    results.sort(key=lambda r: r["probability_30d"], reverse=True)

    print(
        f"[TRACE_EARLY_WARNING_INFERENCE] top result: "
        f"{results[0]['customer_name']} prob={results[0]['probability_30d']:.1f}% "
        f"band={results[0]['warning_band']}",
        flush=True,
    )
    logger.info(
        "[TRACE_EARLY_WARNING_INFERENCE] top=%s prob=%.1f band=%s",
        results[0]["customer_name"],
        results[0]["probability_30d"],
        results[0]["warning_band"],
    )
    return results

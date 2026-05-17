"""
ML Model Service — kết nối model đã train vào API dashboard.
Đọc: models/risk_model_best.pkl + data/gold/gold_features_invoices
Trả về: risk_score, risk_level, top_factors cho từng khách hàng
"""
import pickle
import json
from pathlib import Path

import numpy as np
import pandas as pd

from company_paths import get_project_root

_ROOT = get_project_root()
MODEL_PATH = _ROOT / "models" / "risk_model_best.pkl"
META_PATH = _ROOT / "models" / "risk_model_meta.json"
GOLD_PATH = _ROOT / "data" / "gold" / "gold_features_invoices"
SHAP_PATH = _ROOT / "data" / "gold" / "shap_per_customer.csv"

FEATURES = [
    "late_ratio_1m", "late_ratio_3m", "late_ratio_6m", "late_ratio_12m",
    "avg_delay_3m", "avg_delay_6m",
    "collection_ratio", "collection_ratio_3m",
    "overdue_amt_3m", "total_invoiced_3m",
    "trend_late_1m_vs_3m", "invoice_count",
]

_model_cache = None
_meta_cache  = None
_model_mtime: float | None = None

_gold_cache  = None
_gold_mtime: float | None = None

_shap_cache  = None
_shap_mtime: float | None = None


def _path_mtime(p: Path) -> float | None:
    try:
        return p.stat().st_mtime if p.exists() else None
    except OSError:
        return None


def _native_float(x, default: float = 0.0) -> float:
    """Chuyển numpy scalar / pandas → float thuần (JSON / Flask jsonify)."""
    try:
        if x is None or (isinstance(x, float) and np.isnan(x)):
            return default
        return float(np.asarray(x, dtype=np.float64).item())
    except (TypeError, ValueError, RuntimeError):
        return default


def _load_model():
    global _model_cache, _meta_cache, _model_mtime
    current = _path_mtime(MODEL_PATH)
    if current is None:
        return _model_cache, _meta_cache
    if _model_cache is None or _model_mtime != current:
        try:
            with open(MODEL_PATH, "rb") as f:
                _model_cache = pickle.load(f)
            with open(META_PATH, "r", encoding="utf-8") as f:
                _meta_cache = json.load(f)
            _model_mtime = current
            print(f"[ml_model_service] Model reloaded (mtime changed)", flush=True)
        except Exception as exc:
            print(f"[ml_model_service] Model reload failed: {exc}", flush=True)
    return _model_cache, _meta_cache


def _load_gold():
    global _gold_cache, _gold_mtime
    current = _path_mtime(GOLD_PATH)
    if current is None:
        return _gold_cache
    if _gold_cache is None or _gold_mtime != current:
        try:
            _gold_cache = pd.read_parquet(GOLD_PATH)
            _gold_mtime = current
            print(f"[ml_model_service] Gold cache reloaded (mtime changed)", flush=True)
        except Exception as exc:
            print(f"[ml_model_service] Gold reload failed: {exc}", flush=True)
    return _gold_cache


def _load_shap():
    global _shap_cache, _shap_mtime
    current = _path_mtime(SHAP_PATH)
    if current is None:
        return _shap_cache
    if _shap_cache is None or _shap_mtime != current:
        try:
            _shap_cache = pd.read_csv(SHAP_PATH)
            _shap_mtime = current
            print(f"[ml_model_service] SHAP cache reloaded (mtime changed)", flush=True)
        except Exception as exc:
            print(f"[ml_model_service] SHAP reload failed: {exc}", flush=True)
    return _shap_cache


def get_latest_gold_snapshot():
    """Lấy snapshot tháng mới nhất của từng khách hàng từ Gold layer."""
    df = _load_gold()
    if df is None or df.empty:
        return pd.DataFrame()

    latest = (
        df.sort_values("year_month")
          .groupby("customer_id")
          .last()
          .reset_index()
    )
    return latest


def score_customers_with_model():
    """
    Chạy model trên Gold features → trả về DataFrame với:
    customer_id, risk_probability, risk_score, risk_level, year_month
    """
    model, meta = _load_model()
    if model is None:
        return pd.DataFrame()

    latest = get_latest_gold_snapshot()
    if latest.empty:
        return pd.DataFrame()

    for f in FEATURES:
        if f not in latest.columns:
            latest[f] = 0.0
    X = latest[FEATURES].fillna(0)

    # Predict
    probs = np.asarray(model.predict_proba(X)[:, 1], dtype=np.float64)
    probs = np.clip(np.nan_to_num(probs, nan=0.0), 0.0, 1.0)

    result = latest[["customer_id", "year_month"]].copy()
    result["risk_probability"] = probs
    result["risk_score"]       = (probs * 100).round(0).astype(int)
    result["risk_level"]       = result["risk_score"].apply(
        lambda s: "Cao" if s >= 70 else ("Trung bình" if s >= 40 else "Thấp")
    )

    # Thêm feature chính để giải thích
    for f in ["late_ratio_3m", "avg_delay_3m", "collection_ratio_3m",
              "overdue_amt_3m", "trend_late_1m_vs_3m"]:
        if f in latest.columns:
            result[f] = latest[f].values

    return result.sort_values("risk_probability", ascending=False)


def get_risk_explanation(customer_id: str) -> dict:
    """
    Trả về giải thích rủi ro cho 1 khách hàng cụ thể.
    Dùng SHAP nếu có, fallback về feature importance.
    """
    # Thử SHAP trước
    shap_df = _load_shap()
    if shap_df is not None and not shap_df.empty:
        cust_shap = shap_df[shap_df["customer_id"] == customer_id]
        if not cust_shap.empty:
            latest_shap = cust_shap.sort_values("month").iloc[-1]
            return {
                "source": "shap",
                "customer_id": str(customer_id),
                "predicted_prob": _native_float(latest_shap.get("predicted_prob", 0)),
                "top_factors": str(latest_shap.get("top3_factors", "") or ""),
                "month": str(latest_shap.get("month", "") or ""),
            }

    # Fallback: feature values của tháng mới nhất
    latest = get_latest_gold_snapshot()
    if latest.empty:
        return {}

    cid = str(customer_id).strip()
    latest = latest.assign(_cid=latest["customer_id"].astype(str).str.strip())
    row_df = latest.loc[latest["_cid"] == cid]
    if row_df.empty:
        return {}

    row = row_df.iloc[0]
    model, _ = _load_model()
    if model is None:
        return {}

    vec_dict = {}
    for f in FEATURES:
        if f not in row.index:
            vec_dict[f] = 0.0
            continue
        val = row[f]
        vec_dict[f] = 0.0 if pd.isna(val) else _native_float(val)
    X = pd.DataFrame([vec_dict], dtype="float64")

    prob = _native_float(model.predict_proba(X)[0, 1])
    prob = min(max(prob, 0.0), 1.0)

    # Top factors từ feature importance
    if hasattr(model, "feature_importances_"):
        imp = np.asarray(model.feature_importances_, dtype=np.float64)
        importance = {f: float(imp[i]) for i, f in enumerate(FEATURES)}
    else:
        importance = {f: abs(_native_float(X[f].iloc[0])) for f in FEATURES}

    top_factors = sorted(importance.items(), key=lambda x: x[1], reverse=True)[:3]

    return {
        "source": "feature_importance",
        "customer_id": cid,
        "predicted_prob": prob,
        "risk_score": int(round(prob * 100)),
        "top_factors": [
            {"feature": str(f), "importance": round(_native_float(v), 4)}
            for f, v in top_factors
        ],
        "month": str(row.get("year_month", "") or ""),
    }


def is_model_available() -> bool:
    return MODEL_PATH.exists() and GOLD_PATH.exists()


def get_model_meta() -> dict:
    _, meta = _load_model()
    return meta or {}
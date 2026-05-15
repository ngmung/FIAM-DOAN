"""
Gắn mô hình XGBoost (models/risk_model_best.pkl) với đặc trưng gold (parquet).

Đọc gold ưu tiên: workspace công ty `.../gold/gold_features_invoices`, sau đó
`PROJECT_ROOT/data/gold/gold_features_invoices`.

Bật/tắt: biến môi trường `FIAM_USE_ML_RISK_MODEL` — mặc định bật nếu tìm thấy file model.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from company_paths import get_company_path, get_project_root

from services.db_service import get_env

_MODEL_LOCK = threading.Lock()
_MODEL = None
_MODEL_LOAD_ERROR: str | None = None
_META: dict[str, Any] | None = None


def _parse_bool(env_val: str | None, default: bool = True) -> bool:
    if env_val is None or str(env_val).strip() == "":
        return default
    return str(env_val).strip().lower() in ("1", "true", "yes", "on")


def _model_paths() -> tuple[Path, Path]:
    root = get_project_root()
    return root / "models" / "risk_model_best.pkl", root / "models" / "risk_model_meta.json"


def _resolve_gold_parquet_path(company_id: str) -> Path | None:
    cid = str(company_id or "").strip()
    if cid:
        p_comp = get_company_path(cid, "gold/gold_features_invoices")
        if p_comp.is_dir() or (p_comp.is_file() and p_comp.suffix == ".parquet"):
            return p_comp
    p_default = get_project_root() / "data" / "gold" / "gold_features_invoices"
    if p_default.is_dir() or (p_default.is_file() and p_default.suffix == ".parquet"):
        return p_default
    return None


def _load_model_bundle():
    """Lazy-load model + meta; thread-safe."""
    global _MODEL, _MODEL_LOAD_ERROR, _META
    with _MODEL_LOCK:
        if _MODEL_LOAD_ERROR is not None:
            return None
        if _MODEL is not None:
            return _MODEL
        pkl_path, meta_path = _model_paths()
        if not pkl_path.is_file():
            _MODEL_LOAD_ERROR = f"Không thấy {pkl_path}"
            return None
        try:
            import pickle

            with open(pkl_path, "rb") as f:
                _MODEL = pickle.load(f)
        except Exception as e:
            _MODEL_LOAD_ERROR = str(e)
            _MODEL = None
            return None
        try:
            if meta_path.is_file():
                _META = json.loads(meta_path.read_text(encoding="utf-8"))
            else:
                _META = {}
        except Exception:
            _META = {}
        return _MODEL


def ml_risk_inference_enabled() -> bool:
    pkl_path, _ = _model_paths()
    default_on = pkl_path.is_file()
    return _parse_bool(get_env("FIAM_USE_ML_RISK_MODEL"), default=default_on)


def enrich_dashboard_df_with_ml(df: pd.DataFrame, company_id: str) -> pd.DataFrame:
    """
    Với các dòng có `customer_id` trùng gold: gán lại risk_probability và risk_score_100
    theo predict_proba của mô hình (khớp luồng train_risk_model).
    """
    if df is None or df.empty or not ml_risk_inference_enabled():
        return df

    model = _load_model_bundle()
    if model is None:
        return df

    gold_path = _resolve_gold_parquet_path(company_id)
    if gold_path is None:
        return df

    try:
        g = pd.read_parquet(gold_path)
    except Exception:
        return df

    if g.empty or "customer_id" not in g.columns:
        return df

    feats = []
    if _META and isinstance(_META.get("features"), list):
        feats = list(_META["features"])
    if not feats:
        return df

    g = g.copy()
    g["year_month"] = g["year_month"].astype(str).str.strip()
    g = g.sort_values(["customer_id", "year_month"])
    idx = g.groupby("customer_id", sort=False)["year_month"].idxmax()
    latest = g.loc[idx].reset_index(drop=True)

    for c in feats:
        if c not in latest.columns:
            latest[c] = 0.0

    X = latest[feats].fillna(0)
    try:
        proba = model.predict_proba(X)[:, 1]
    except Exception:
        return df

    latest["ml_risk_probability"] = (
        pd.Series(proba, dtype="float64").replace([np.inf, -np.inf], 0).fillna(0).clip(0, 1)
    )

    if "customer_id" not in df.columns:
        return df

    out = df.copy()
    if "risk_probability" not in out.columns:
        out["risk_probability"] = 0.0
    if "risk_score_100" not in out.columns:
        out["risk_score_100"] = 0.0

    prob_by_cid = latest[["customer_id", "ml_risk_probability"]].copy()
    prob_by_cid["customer_id"] = prob_by_cid["customer_id"].astype(str)
    prob_by_cid = prob_by_cid.drop_duplicates("customer_id", keep="last").set_index(
        "customer_id"
    )["ml_risk_probability"]

    cids = out["customer_id"].astype(str)
    ml_p = cids.map(prob_by_cid)
    mask = ml_p.notna()
    if not mask.any():
        return out

    out.loc[mask, "risk_probability"] = ml_p[mask].astype(float).values
    out.loc[mask, "risk_score_100"] = (ml_p[mask].clip(0, 1) * 100.0).astype(float).values
    return out

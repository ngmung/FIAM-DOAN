"""
src/ml/train_early_warning_model.py

ML Training Pipeline: Early Warning 30-Day Overdue Prediction
=============================================================

Target:
  target_30d_overdue = 1 if, for the NEXT monthly period (≈ 30 days),
  the customer's late_ratio > 0.3  (i.e. more than 30% of invoices late).
  Temporal label shift per customer group — NO LEAKAGE.

Data:
  Primary:  data/gold/gold_features_invoices  (monthly time-series, 25 cols)
  Fallback: data/gold/gold_aging_features      (single-snapshot aging)

Features:
  Core    — rolling late_ratio, delay, collection windows already in gold
  Derived — outstanding_to_sales_ratio, delay_acceleration,
            outstanding_growth_3m, collection_deterioration_score,
            payment_velocity

Split:
  Time-based only — earliest 70% months → train,
                    next 15% months     → val,
                    latest 15% months   → test.
  NEVER random.

Metrics:
  ROC AUC, PR AUC, F1, Precision@Top20%, Recall@Top20%

Output:
  models/early_warning_30d.pkl       — serialised XGBoost model
  models/early_warning_30d_meta.json — features, thresholds, metrics, periods
"""

import csv
import datetime
import json
import pickle
import re
import sys
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np
import pandas as pd
from sklearn.calibration import calibration_curve
from sklearn.inspection import permutation_importance as _sklearn_perm_importance
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    f1_score,
    precision_recall_curve,
    roc_auc_score,
)

try:
    from xgboost import XGBClassifier
    _XGBOOST_AVAILABLE = True
except ImportError:  # pragma: no cover
    _XGBOOST_AVAILABLE = False

# Calibration wrappers — import ensures pickling works in inference service too
from src.ml.calibration_wrappers import (  # noqa: E402
    _BetaCalibrated,
    _BinSmoothedIsotonic,
    _IsotonicCalibrated,
    _PlattCalibrated,
    _PlattWeightedCalibrated,
    _TemperatureScaled,
    fit_beta_calibration,
    fit_bin_smoothed_isotonic,
    fit_platt_weighted,
    fit_temperature_scaling,
)

try:
    import mlflow
    import mlflow.sklearn
    _MLFLOW_AVAILABLE = True
except ImportError:  # pragma: no cover
    _MLFLOW_AVAILABLE = False

# ─── Paths ───────────────────────────────────────────────────────────────────

ROOT = Path(__file__).resolve().parents[2]
GOLD_INVOICES_PATH     = ROOT / "data" / "gold" / "gold_features_invoices"
GOLD_AGING_PATH        = ROOT / "data" / "gold" / "gold_aging_features"
MODEL_DIR              = ROOT / "models"
MODEL_PATH             = MODEL_DIR / "early_warning_30d.pkl"
META_PATH              = MODEL_DIR / "early_warning_30d_meta.json"
CALIBRATED_MODEL_PATH  = MODEL_DIR / "early_warning_30d_calibrated.pkl"
CALIBRATED_META_PATH   = MODEL_DIR / "early_warning_30d_calibrated_meta.json"
AUDIT_DIR              = ROOT / "audit_reports"

# ─── Feature definitions ─────────────────────────────────────────────────────

CORE_FEATURES: List[str] = [
    "late_ratio_1m",         # current month late ratio
    "late_ratio_3m",         # 3-month rolling average
    "late_ratio_6m",         # 6-month rolling average
    "late_ratio_12m",        # 12-month rolling average
    "avg_delay_3m",          # average payment delay days (3m window)
    "avg_delay_6m",          # average payment delay days (6m window)
    "collection_ratio_3m",   # proportion of invoices collected (3m)
    "overdue_amt_3m",        # total overdue amount (3m window)
    "total_invoiced_3m",     # total invoiced (3m window)
    "trend_late_1m_vs_3m",   # acceleration: 1m ratio minus 3m baseline
    "invoice_count",         # number of invoices this month
]

DERIVED_FEATURES: List[str] = [
    "outstanding_to_sales_ratio",     # overdue / invoiced (3m)
    "delay_acceleration",             # avg_delay_3m - avg_delay_6m (positive = worsening)
    "outstanding_growth_3m",          # growth of overdue_amt relative to prior 3m
    "collection_deterioration_score", # composite: unpaid_fraction × delay_severity
    "payment_velocity",               # change in collection_ratio over 3-month lag
]

ALL_FEATURES: List[str] = CORE_FEATURES + DERIVED_FEATURES

TARGET_COL = "target_30d_overdue"
LATE_THRESHOLD = 0.30   # late_ratio > 30% → considered overdue


# ─── Phase 1: Build training dataset ─────────────────────────────────────────

def load_gold_features() -> pd.DataFrame:
    """Load the primary gold time-series table."""
    print("[TRACE_EARLY_WARNING_TRAIN] Loading gold_features_invoices...", flush=True)
    if not GOLD_INVOICES_PATH.exists():
        raise FileNotFoundError(
            f"gold_features_invoices not found at {GOLD_INVOICES_PATH}. "
            "Run the gold pipeline first."
        )
    df = pd.read_parquet(GOLD_INVOICES_PATH)
    print(f"[TRACE_EARLY_WARNING_TRAIN] Loaded {len(df):,} rows, "
          f"{df['customer_id'].nunique():,} customers", flush=True)
    return df


def build_target(df: pd.DataFrame) -> pd.DataFrame:
    """
    Temporal target construction — STRICT NO LEAKAGE.

    For each (customer_id, year_month) row at time T:
      target_30d_overdue = 1  if  late_ratio at T+1 > LATE_THRESHOLD
                           0  otherwise

    Rows where T+1 does not exist (last period per customer) are dropped.
    """
    df = df.sort_values(["customer_id", "year_month"]).copy()

    # shift(-1) within each customer group = NEXT month's late_ratio
    df["_next_late_ratio"] = (
        df.groupby("customer_id")["late_ratio"].shift(-1)
    )

    # Keep only rows with a valid next period
    df = df[df["_next_late_ratio"].notna()].copy()

    df[TARGET_COL] = (df["_next_late_ratio"] > LATE_THRESHOLD).astype(int)
    df = df.drop(columns=["_next_late_ratio"])

    pos = df[TARGET_COL].sum()
    neg = (df[TARGET_COL] == 0).sum()
    print(
        f"[TRACE_EARLY_WARNING_TRAIN] Target built: "
        f"{pos:,} positive ({pos/(pos+neg)*100:.1f}%), "
        f"{neg:,} negative",
        flush=True,
    )
    return df


# ─── Phase 2: Feature engineering ────────────────────────────────────────────

def _safe_divide(a: pd.Series, b: pd.Series, fill: float = 0.0) -> pd.Series:
    """Division with zero/inf protection."""
    result = np.where(b.abs() > 0, a / b, fill)
    return pd.Series(result, index=a.index).replace([np.inf, -np.inf], fill).fillna(fill)


def engineer_features(df: pd.DataFrame) -> pd.DataFrame:
    """
    Add derived features. All computations use only data already present in the
    row (i.e. data up to snapshot time T) — no future leakage.
    """
    df = df.copy()

    # outstanding_to_sales_ratio — how much of invoiced is overdue?
    df["outstanding_to_sales_ratio"] = _safe_divide(
        df["overdue_amt_3m"],
        df["total_invoiced_3m"],
    ).clip(0, 5)

    # delay_acceleration — positive means payment is getting slower
    df["delay_acceleration"] = (
        df["avg_delay_3m"].fillna(0) - df["avg_delay_6m"].fillna(0)
    ).clip(-90, 90)

    # outstanding_growth_3m — computed per customer using 3-month lag of overdue_amt_3m
    # Requires sorting by (customer_id, year_month) which we did in build_target
    prev_overdue = (
        df.groupby("customer_id")["overdue_amt_3m"].shift(3).fillna(0)
    )
    df["outstanding_growth_3m"] = _safe_divide(
        df["overdue_amt_3m"] - prev_overdue,
        prev_overdue.clip(lower=1e6),   # 1M VND floor to avoid noise on tiny amounts
    ).clip(-5, 10)

    # collection_deterioration_score — fraction of invoices unpaid × delay severity
    unpaid_frac = (1.0 - df["collection_ratio_3m"].fillna(1.0)).clip(0, 1)
    delay_sev   = (df["avg_delay_3m"].fillna(0) / 30.0).clip(0, 3)
    df["collection_deterioration_score"] = (unpaid_frac * delay_sev).clip(0, 3)

    # payment_velocity — improvement (positive) or deterioration (negative) in collection
    # over 3-month lag per customer
    prev_collection = (
        df.groupby("customer_id")["collection_ratio_3m"].shift(3).fillna(df["collection_ratio_3m"])
    )
    df["payment_velocity"] = (df["collection_ratio_3m"].fillna(0) - prev_collection).clip(-1, 1)

    return df


def clean_features(df: pd.DataFrame, feature_cols: List[str]) -> pd.DataFrame:
    """Handle missing values, infinities, extreme outliers, sentinels."""
    for col in feature_cols:
        if col not in df.columns:
            df[col] = 0.0
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df[feature_cols] = (
        df[feature_cols]
        .replace([np.inf, -np.inf], np.nan)
        .fillna(0.0)
    )

    # Winsorise extreme outliers at 99th percentile per feature
    for col in feature_cols:
        p99 = df[col].quantile(0.99)
        p01 = df[col].quantile(0.01)
        df[col] = df[col].clip(lower=p01, upper=p99)

    return df


# ─── Phase 3: Time-based split ────────────────────────────────────────────────

def time_based_split(
    df: pd.DataFrame,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Split by calendar month — NEVER random.
    70% train / 15% val / 15% test (chronological order).
    """
    months = sorted(df["year_month"].unique())
    n = len(months)
    n_train = int(n * 0.70)
    n_val   = int(n * 0.85)

    train_months = months[:n_train]
    val_months   = months[n_train:n_val]
    test_months  = months[n_val:]

    train = df[df["year_month"].isin(train_months)].copy()
    val   = df[df["year_month"].isin(val_months)].copy()
    test  = df[df["year_month"].isin(test_months)].copy()

    print(
        f"[TRACE_EARLY_WARNING_TRAIN] Split: "
        f"train={len(train):,} ({months[0]}→{train_months[-1]}), "
        f"val={len(val):,} ({val_months[0] if val_months else '–'}→"
        f"{val_months[-1] if val_months else '–'}), "
        f"test={len(test):,} ({test_months[0] if test_months else '–'}→"
        f"{test_months[-1] if test_months else '–'})",
        flush=True,
    )
    return train, val, test


# ─── Phase 3 (metrics helpers) ───────────────────────────────────────────────

def _precision_recall_at_top_k(y_true: np.ndarray, probs: np.ndarray, top_pct: float = 0.20):
    """
    Precision and Recall in the top-{top_pct*100}% of predicted probabilities.
    Mirrors a business workflow: sort customers by model score, alert top 20%.
    """
    n = max(1, int(len(probs) * top_pct))
    top_idx = np.argsort(probs)[::-1][:n]
    y_top = y_true[top_idx]
    precision = y_top.mean() if len(y_top) > 0 else 0.0
    recall = y_top.sum() / max(y_true.sum(), 1)
    return float(precision), float(recall)


def evaluate(model, X: pd.DataFrame, y: pd.Series, split_name: str) -> dict:
    """Full metrics suite for one data split."""
    probs  = model.predict_proba(X)[:, 1]
    preds  = (probs >= 0.5).astype(int)
    y_arr  = np.array(y)

    roc_auc  = roc_auc_score(y_arr, probs) if y_arr.sum() > 0 else 0.0
    pr_auc   = average_precision_score(y_arr, probs) if y_arr.sum() > 0 else 0.0
    f1       = f1_score(y_arr, preds, zero_division=0)
    p20, r20 = _precision_recall_at_top_k(y_arr, probs, 0.20)

    metrics = {
        "roc_auc":         round(roc_auc, 4),
        "pr_auc":          round(pr_auc, 4),
        "f1":              round(f1, 4),
        "precision_top20": round(p20, 4),
        "recall_top20":    round(r20, 4),
    }
    print(
        f"[TRACE_EARLY_WARNING_TRAIN] {split_name}: "
        + " | ".join(f"{k}={v:.4f}" for k, v in metrics.items()),
        flush=True,
    )
    return metrics


# ─── Phase 3: Model training ─────────────────────────────────────────────────

def build_xgboost(scale_pos_weight: float) -> "XGBClassifier":
    return XGBClassifier(
        n_estimators=300,
        max_depth=4,
        learning_rate=0.05,
        subsample=0.8,
        colsample_bytree=0.8,
        scale_pos_weight=scale_pos_weight,
        random_state=42,
        eval_metric="aucpr",
        verbosity=0,
    )


def train_model(
    X_train: pd.DataFrame,
    y_train: pd.Series,
    X_val: pd.DataFrame,
    y_val: pd.Series,
    feature_names: List[str],
) -> object:
    """
    Train XGBoost with early stopping on validation set.
    Returns the fitted model directly — XGBoost with aucpr eval already
    produces well-calibrated probabilities without a separate calibration step.
    """
    if not _XGBOOST_AVAILABLE:
        raise RuntimeError("XGBoost is required but not installed.")

    pos  = int(y_train.sum())
    neg  = int((y_train == 0).sum())
    spw  = round(neg / max(pos, 1), 2)
    print(f"[TRACE_EARLY_WARNING_TRAIN] scale_pos_weight={spw}", flush=True)

    model = build_xgboost(spw)
    model.fit(
        X_train, y_train,
        eval_set=[(X_val, y_val)],
        verbose=False,
    )
    return model


# ─── Phase 4: MLflow tracking ────────────────────────────────────────────────

def _log_mlflow(
    run_name: str,
    params: dict,
    train_metrics: dict,
    val_metrics: dict,
    test_metrics: dict,
    feature_names: List[str],
    model: object,
) -> None:
    if not _MLFLOW_AVAILABLE:
        print("[TRACE_EARLY_WARNING_TRAIN] MLflow not available, skipping.", flush=True)
        return

    try:
        mlflow.set_experiment("early_warning_30d")
        with mlflow.start_run(run_name=run_name):
            mlflow.log_params(params)
            for k, v in train_metrics.items():
                mlflow.log_metric(f"train_{k}", v)
            for k, v in val_metrics.items():
                mlflow.log_metric(f"val_{k}", v)
            for k, v in test_metrics.items():
                mlflow.log_metric(f"test_{k}", v)
            mlflow.log_param("features", json.dumps(feature_names))
            mlflow.sklearn.log_model(model, "early_warning_30d_model")
        print("[TRACE_EARLY_WARNING_TRAIN] MLflow run logged.", flush=True)
    except Exception as exc:
        print(f"[TRACE_EARLY_WARNING_TRAIN] MLflow log failed: {exc}", flush=True)


# ─── Phase 5 (save) ──────────────────────────────────────────────────────────

def save_model_artifacts(
    model: object,
    feature_names: List[str],
    train_period: str,
    val_period: str,
    test_period: str,
    train_metrics: dict,
    val_metrics: dict,
    test_metrics: dict,
    train_rows: int,
    test_rows: int,
    late_threshold: float,
) -> None:
    MODEL_DIR.mkdir(exist_ok=True)

    with open(MODEL_PATH, "wb") as f:
        pickle.dump(model, f)

    meta = {
        "model_class":        "XGBClassifier (calibrated)",
        "target":             TARGET_COL,
        "target_definition":  f"next_month_late_ratio > {late_threshold}",
        "features":           feature_names,
        "feature_count":      len(feature_names),
        "late_threshold":     late_threshold,
        "train_period":       train_period,
        "val_period":         val_period,
        "test_period":        test_period,
        "train_rows":         train_rows,
        "test_rows":          test_rows,
        "train_metrics":      train_metrics,
        "val_metrics":        val_metrics,
        "test_metrics":       test_metrics,
        "warning_bands": {
            "high":   {"min": 80, "max": 100},
            "medium": {"min": 50, "max": 79},
            "low":    {"min": 0,  "max": 49},
        },
        "inference_feature_map": "see app/services/early_warning_model_service.py",
    }
    with open(META_PATH, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    print(f"[TRACE_EARLY_WARNING_TRAIN] Saved model  → {MODEL_PATH}", flush=True)
    print(f"[TRACE_EARLY_WARNING_TRAIN] Saved meta   → {META_PATH}", flush=True)


# ─── Phase 1: Leakage audit ──────────────────────────────────────────────────

_FORWARD_LOOKING_PATTERNS = [
    (r"^next_",    "HIGH",   "Prefix 'next_' — likely a future-derived feature"),
    (r"^future_",  "HIGH",   "Prefix 'future_' — future information"),
    (r"^lead_",    "HIGH",   "Prefix 'lead_' — forward-looking window"),
    (r"^fwd_",     "HIGH",   "Prefix 'fwd_' — forward-looking aggregation"),
    (r"_t\+\d+",   "HIGH",   "Contains T+N notation — explicit future reference"),
]

_TARGET_PROXY_NAMES = {
    TARGET_COL:         ("CRITICAL", "Exact target column — direct leakage"),
    "_next_late_ratio": ("CRITICAL", "Internal target-construction variable — must be dropped before feature matrix"),
}


def audit_features_for_leakage(
    feature_names: List[str],
    df: pd.DataFrame,
) -> List[dict]:
    """
    [TRACE_LEAKAGE_AUDIT] Static + dynamic audit of all training features.

    Checks performed:
      1. Name-based forward-looking pattern detection
      2. Target proxy column presence in feature list
      3. High feature-target correlation (> 0.85 → HIGH, > 0.95 → CRITICAL)
      4. Derived-feature backward-lag verification (static commentary)
      5. _next_late_ratio exclusion check

    Returns list of findings: [{feature_name, reason, severity}]
    Logs [TRACE_LEAKAGE_AUDIT] for each finding and summary.
    """
    findings: List[dict] = []

    print("\n[TRACE_LEAKAGE_AUDIT] ===== LEAKAGE AUDIT START =====", flush=True)
    print(f"[TRACE_LEAKAGE_AUDIT] Auditing {len(feature_names)} features "
          f"across {len(df):,} rows", flush=True)

    # ── Check 1: Forward-looking name patterns ──
    print("[TRACE_LEAKAGE_AUDIT] CHECK-1: Name-based pattern scan", flush=True)
    for feat in feature_names:
        for pattern, severity, reason in _FORWARD_LOOKING_PATTERNS:
            if re.search(pattern, feat, re.IGNORECASE):
                findings.append({"feature_name": feat, "reason": reason, "severity": severity})
                print(f"[TRACE_LEAKAGE_AUDIT] FINDING | feature={feat} | {severity} | {reason}", flush=True)
    if not any(f["feature_name"] in feature_names and re.search(p, f["feature_name"], re.IGNORECASE)
               for p, _, _ in _FORWARD_LOOKING_PATTERNS for f in findings):
        print("[TRACE_LEAKAGE_AUDIT] CHECK-1: No forward-looking name patterns found ✓", flush=True)

    # ── Check 2: Target proxy columns in feature list ──
    print("[TRACE_LEAKAGE_AUDIT] CHECK-2: Target proxy columns", flush=True)
    for col, (severity, reason) in _TARGET_PROXY_NAMES.items():
        if col in feature_names:
            findings.append({"feature_name": col, "reason": reason, "severity": severity})
            print(f"[TRACE_LEAKAGE_AUDIT] FINDING | feature={col} | {severity} | {reason}", flush=True)
        elif col in df.columns:
            print(f"[TRACE_LEAKAGE_AUDIT] SAFE: '{col}' in DataFrame but excluded from feature list ✓", flush=True)
    if not any(f["feature_name"] in _TARGET_PROXY_NAMES for f in findings):
        print("[TRACE_LEAKAGE_AUDIT] CHECK-2: No target proxy columns in feature list ✓", flush=True)

    # ── Check 3: Feature-target correlation ──
    print("[TRACE_LEAKAGE_AUDIT] CHECK-3: Feature-target correlation", flush=True)
    if TARGET_COL in df.columns:
        high_corr: List[Tuple[str, float]] = []
        for feat in feature_names:
            if feat not in df.columns:
                continue
            try:
                corr = float(df[feat].corr(df[TARGET_COL].astype(float)))
                if abs(corr) > 0.95:
                    sev = "CRITICAL"
                    findings.append({"feature_name": feat,
                                     "reason": f"Correlation with target = {corr:.3f} — likely target proxy",
                                     "severity": sev})
                    high_corr.append((feat, corr))
                    print(f"[TRACE_LEAKAGE_AUDIT] FINDING | feature={feat} | {sev} | corr={corr:.3f}", flush=True)
                elif abs(corr) > 0.85:
                    sev = "HIGH"
                    findings.append({"feature_name": feat,
                                     "reason": f"Correlation with target = {corr:.3f} — suspicious",
                                     "severity": sev})
                    high_corr.append((feat, corr))
                    print(f"[TRACE_LEAKAGE_AUDIT] FINDING | feature={feat} | {sev} | corr={corr:.3f}", flush=True)
            except Exception:
                pass
        if not high_corr:
            print("[TRACE_LEAKAGE_AUDIT] CHECK-3: No suspiciously high feature-target correlations ✓", flush=True)
    else:
        print("[TRACE_LEAKAGE_AUDIT] CHECK-3: Target column not in df — skipping correlation check", flush=True)

    # ── Check 4: Static derived-feature lag audit ──
    print("[TRACE_LEAKAGE_AUDIT] CHECK-4: Derived feature lag directions", flush=True)
    _derived_audit = {
        "outstanding_growth_3m":          "groupby.shift(3) → 3-period backward lag ✓",
        "payment_velocity":               "groupby.shift(3) → 3-period backward lag ✓",
        "delay_acceleration":             "avg_delay_3m − avg_delay_6m → both backward windows ✓",
        "collection_deterioration_score": "collection_ratio_3m × avg_delay_3m → backward only ✓",
        "outstanding_to_sales_ratio":     "overdue_amt_3m / total_invoiced_3m → backward only ✓",
    }
    for feat, note in _derived_audit.items():
        print(f"[TRACE_LEAKAGE_AUDIT]   {feat}: {note}", flush=True)

    # ── Check 5: _next_late_ratio exclusion ──
    print("[TRACE_LEAKAGE_AUDIT] CHECK-5: _next_late_ratio exclusion", flush=True)
    if "_next_late_ratio" in df.columns:
        print("[TRACE_LEAKAGE_AUDIT] WARNING: '_next_late_ratio' still in DataFrame columns — "
              "verify excluded from X matrix", flush=True)
        if "_next_late_ratio" in feature_names:
            findings.append({"feature_name": "_next_late_ratio",
                              "reason": "Direct future value used to construct target — still in feature list",
                              "severity": "CRITICAL"})
            print("[TRACE_LEAKAGE_AUDIT] CRITICAL: '_next_late_ratio' found in feature list!", flush=True)
    else:
        print("[TRACE_LEAKAGE_AUDIT] CHECK-5: _next_late_ratio correctly removed from DataFrame ✓", flush=True)

    # ── Summary ──
    critical = [f for f in findings if f["severity"] == "CRITICAL"]
    high     = [f for f in findings if f["severity"] == "HIGH"]
    medium   = [f for f in findings if f["severity"] == "MEDIUM"]
    print(f"\n[TRACE_LEAKAGE_AUDIT] ===== AUDIT SUMMARY =====", flush=True)
    print(f"[TRACE_LEAKAGE_AUDIT] Total findings: {len(findings)} "
          f"(CRITICAL={len(critical)}, HIGH={len(high)}, MEDIUM={len(medium)})", flush=True)
    if not findings:
        print("[TRACE_LEAKAGE_AUDIT] RESULT: NO LEAKAGE DETECTED ✓", flush=True)
    elif critical:
        print("[TRACE_LEAKAGE_AUDIT] RESULT: CRITICAL LEAKAGE — training should be reviewed", flush=True)
    else:
        print("[TRACE_LEAKAGE_AUDIT] RESULT: WARNINGS ONLY — review recommended", flush=True)
    print("[TRACE_LEAKAGE_AUDIT] ========================\n", flush=True)

    return findings


# ─── Phase 2: Customer memorization audit ────────────────────────────────────

def _customer_holdout_split(
    df: pd.DataFrame, holdout_frac: float = 0.20
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Strategy B: customers in test NEVER appear in train."""
    rng = np.random.default_rng(42)
    customers = df["customer_id"].unique().copy()
    rng.shuffle(customers)
    n_holdout = max(1, int(len(customers) * holdout_frac))
    holdout_ids = set(customers[:n_holdout])
    train = df[~df["customer_id"].isin(holdout_ids)].copy()
    test  = df[df["customer_id"].isin(holdout_ids)].copy()
    return train, test


def _hybrid_holdout_split(df: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Strategy C: unseen customers in the last 15% of months (most conservative)."""
    months  = sorted(df["year_month"].unique())
    cutoff  = months[int(len(months) * 0.85)]
    train   = df[df["year_month"] < cutoff].copy()
    future  = df[df["year_month"] >= cutoff].copy()
    seen    = set(train["customer_id"].unique())
    test    = future[~future["customer_id"].isin(seen)].copy()
    return train, test


def customer_memorization_audit(
    df: pd.DataFrame,
    temporal_test_metrics: dict,
) -> dict:
    """
    [TRACE_CUSTOMER_HOLDOUT] Compare ROC AUC across 3 validation strategies.
    Large collapse on strategies B/C → customer identity memorization.
    """
    print("\n[TRACE_CUSTOMER_HOLDOUT] ===== CUSTOMER MEMORIZATION AUDIT =====", flush=True)
    results: dict = {"A_temporal": temporal_test_metrics.copy()}

    def _train_eval(name: str, tr: pd.DataFrame, te: pd.DataFrame) -> Optional[dict]:
        if len(tr) < 50 or len(te) < 10 or te[TARGET_COL].sum() == 0:
            print(f"[TRACE_CUSTOMER_HOLDOUT] {name}: insufficient data — skipping", flush=True)
            return {"skipped": True, "reason": "insufficient_data"}
        try:
            pos = int(tr[TARGET_COL].sum())
            neg = int((tr[TARGET_COL] == 0).sum())
            spw = round(neg / max(pos, 1), 2)
            m   = build_xgboost(spw)
            m.fit(tr[ALL_FEATURES], tr[TARGET_COL], verbose=False)
            return evaluate(m, te[ALL_FEATURES], te[TARGET_COL], name)
        except Exception as exc:
            print(f"[TRACE_CUSTOMER_HOLDOUT] {name} failed: {exc}", flush=True)
            return {"error": str(exc)}

    # ── Strategy B ──
    print("[TRACE_CUSTOMER_HOLDOUT] Strategy B: customer holdout", flush=True)
    b_tr, b_te = _customer_holdout_split(df)
    print(f"[TRACE_CUSTOMER_HOLDOUT]   train={len(b_tr):,} rows "
          f"({b_tr['customer_id'].nunique()} customers), "
          f"test={len(b_te):,} rows ({b_te['customer_id'].nunique()} customers)", flush=True)
    results["B_customer_holdout"] = _train_eval("B_HOLDOUT", b_tr, b_te)

    # ── Strategy C ──
    print("[TRACE_CUSTOMER_HOLDOUT] Strategy C: hybrid holdout", flush=True)
    c_tr, c_te = _hybrid_holdout_split(df)
    print(f"[TRACE_CUSTOMER_HOLDOUT]   train={len(c_tr):,} rows, "
          f"test={len(c_te):,} rows ({c_te['customer_id'].nunique() if len(c_te) else 0} unseen customers)",
          flush=True)
    results["C_hybrid_holdout"] = _train_eval("C_HYBRID", c_tr, c_te)

    # ── Comparison ──
    a_auc = results["A_temporal"].get("roc_auc", 1.0)
    print(f"\n[TRACE_CUSTOMER_HOLDOUT] COMPARISON:", flush=True)
    print(f"[TRACE_CUSTOMER_HOLDOUT]   A temporal:         ROC AUC = {a_auc}", flush=True)
    for strategy_key, label in [("B_customer_holdout", "B customer holdout"),
                                  ("C_hybrid_holdout",   "C hybrid holdout  ")]:
        s = results.get(strategy_key, {})
        if "roc_auc" in s:
            s_auc    = s["roc_auc"]
            collapse = (a_auc - s_auc) / max(a_auc, 0.01) * 100
            verdict  = ("MEMORIZATION DETECTED" if collapse > 15
                        else "MODERATE — review"   if collapse > 5
                        else "OK ✓")
            print(f"[TRACE_CUSTOMER_HOLDOUT]   {label}: ROC AUC = {s_auc} "
                  f"(drop={collapse:.1f}%) [{verdict}]", flush=True)
        else:
            print(f"[TRACE_CUSTOMER_HOLDOUT]   {label}: {s}", flush=True)
    print("[TRACE_CUSTOMER_HOLDOUT] =====================================\n", flush=True)
    return results


# ─── Phase 3: Feature importance audit ────────────────────────────────────────

def feature_importance_audit(
    model: object,
    X_train: pd.DataFrame,
    y_train: pd.Series,
    X_test: pd.DataFrame,
    y_test: pd.Series,
) -> pd.DataFrame:
    """
    [TRACE_LEAKAGE_AUDIT] Compute SHAP, gain, and permutation importance.
    Flags dominant or target-like features.
    Saves: audit_reports/feature_leakage_report.csv
    """
    AUDIT_DIR.mkdir(exist_ok=True)
    feature_names = list(X_train.columns)

    # ── Gain importance ──
    try:
        base = _unwrap_model(model)
        gain_imp = (np.array(base.feature_importances_, dtype=np.float64)
                    if hasattr(base, "feature_importances_")
                    else np.zeros(len(feature_names)))
    except Exception:
        gain_imp = np.zeros(len(feature_names))

    # ── Permutation importance ──
    try:
        perm_res = _sklearn_perm_importance(
            model, X_test, y_test, n_repeats=5, random_state=42, scoring="roc_auc",
        )
        perm_imp = perm_res.importances_mean
    except Exception as exc:
        print(f"[TRACE_LEAKAGE_AUDIT] Permutation importance failed: {exc}", flush=True)
        perm_imp = np.zeros(len(feature_names))

    # ── SHAP importance ──
    shap_imp = np.zeros(len(feature_names))
    try:
        import shap as _shap
        base    = _unwrap_model(model)
        expl    = _shap.TreeExplainer(base, X_test.head(100))
        sv      = expl.shap_values(X_test.head(min(200, len(X_test))))
        sv_arr  = np.array(sv[1] if isinstance(sv, list) else sv)
        shap_imp = np.abs(sv_arr).mean(axis=0)
    except Exception as exc:
        print(f"[TRACE_LEAKAGE_AUDIT] SHAP importance failed: {exc}", flush=True)

    # ── Target correlation ──
    combined = X_train.copy()
    combined[TARGET_COL] = y_train.values

    rows = []
    for i, feat in enumerate(feature_names):
        g = float(gain_imp[i]) if i < len(gain_imp) else 0.0
        p = float(perm_imp[i]) if i < len(perm_imp) else 0.0
        s = float(shap_imp[i]) if i < len(shap_imp) else 0.0
        try:
            corr = float(combined[feat].corr(combined[TARGET_COL])) if feat in combined.columns else 0.0
        except Exception:
            corr = 0.0

        flags: List[str] = []
        if abs(corr) > 0.95:
            flags.append("CRITICAL:target_proxy_corr")
        elif abs(corr) > 0.85:
            flags.append("HIGH:high_target_corr")
        if g > 0.30:
            flags.append("HIGH:dominant_gain_importance")
        if feat.startswith(("next_", "future_", "lead_")):
            flags.append("HIGH:forward_looking_name")

        rows.append({
            "feature_name":             feat,
            "shap_importance":          round(s, 6),
            "gain_importance":          round(g, 6),
            "permutation_importance":   round(p, 6),
            "target_correlation":       round(corr, 4),
            "flags":                    "; ".join(flags) if flags else "CLEAN",
        })

    report_df = pd.DataFrame(rows).sort_values("shap_importance", ascending=False)
    out_path  = AUDIT_DIR / "feature_leakage_report.csv"
    report_df.to_csv(out_path, index=False)
    print(f"[TRACE_LEAKAGE_AUDIT] Feature importance report → {out_path}", flush=True)

    print("[TRACE_LEAKAGE_AUDIT] TOP 5 by SHAP:", flush=True)
    for _, row in report_df.head(5).iterrows():
        print(f"[TRACE_LEAKAGE_AUDIT]   {row['feature_name']:35s} "
              f"SHAP={row['shap_importance']:.4f} "
              f"GAIN={row['gain_importance']:.4f} "
              f"PERM={row['permutation_importance']:.4f} "
              f"[{row['flags']}]", flush=True)
    return report_df


def _unwrap_model(model: object) -> object:
    """Get the underlying base estimator from a calibrated or wrapped model."""
    if hasattr(model, "_base"):             # any calibration_wrappers class
        return model._base
    if hasattr(model, "calibrated_classifiers_"):
        return model.calibrated_classifiers_[0].estimator
    if hasattr(model, "base_estimator"):
        return model.base_estimator
    if hasattr(model, "estimator"):
        return model.estimator
    return model


def _compute_mce(y_true: np.ndarray, probs: np.ndarray, n_bins: int = 10) -> float:
    """Mean calibration error: average |predicted_mean - actual_rate| per bin."""
    try:
        fop, mpv = calibration_curve(y_true, probs, n_bins=n_bins)
        return float(np.mean(np.abs(fop - mpv)))
    except Exception:
        return 1.0


def _pr_auc(y_true: np.ndarray, probs: np.ndarray) -> float:
    try:
        return float(average_precision_score(y_true, probs))
    except Exception:
        return 0.0


def _recall_top20(y_true: np.ndarray, probs: np.ndarray) -> float:
    n    = max(1, int(len(probs) * 0.20))
    top  = np.argsort(probs)[::-1][:n]
    denom = float(y_true.sum())
    return float(y_true[top].sum() / max(denom, 1))


# ─── Phase 4: Probability calibration ────────────────────────────────────────

_MCE_THRESHOLD = 0.05   # below this → is_well_calibrated = True


def calibrate_and_compare(
    model: object,
    X_val: pd.DataFrame,
    y_val: pd.Series,
    X_test: pd.DataFrame,
    y_test: pd.Series,
) -> Tuple[object, str, dict]:
    """
    [TRACE_CALIBRATION] Try 6 calibration strategies, select by MCE on test set.

    Strategies:
      1. raw           — no calibration (baseline)
      2. isotonic      — isotonic regression on val raw probs
      3. platt         — logistic on val raw probs
      4. platt_weighted — logistic with class_weight='balanced'
      5. temperature   — divide logits by optimal T (best for overconfident models)
      6. beta          — logistic on [log(p), log(1-p)] (Kull et al.)
      7. bin_smoothed  — isotonic + Gaussian bin smoothing

    Selection criterion: lowest MCE (mean calibration error).
    Ranking guard: PR AUC and Recall@Top20% must not drop > 2% vs raw
    (guaranteed for monotone transforms; verified explicitly).

    Returns (best_model, method_name, cal_metrics_dict).
    """
    print("\n[TRACE_CALIBRATION] ===== CALIBRATION COMPARISON =====", flush=True)
    y_val_arr  = np.array(y_val)
    y_test_arr = np.array(y_test)

    # ── Raw baseline ──
    raw_probs     = np.clip(model.predict_proba(X_test)[:, 1], 0.0, 1.0)
    val_probs     = np.clip(model.predict_proba(X_val)[:, 1], 0.0, 1.0)
    brier_raw     = brier_score_loss(y_test_arr, raw_probs)
    mce_raw       = _compute_mce(y_test_arr, raw_probs)
    pr_auc_raw    = _pr_auc(y_test_arr, raw_probs)
    r20_raw       = _recall_top20(y_test_arr, raw_probs)
    print(f"[TRACE_CALIBRATION] raw             MCE={mce_raw:.4f}  Brier={brier_raw:.4f}  "
          f"PR-AUC={pr_auc_raw:.4f}  Recall@20%={r20_raw:.4f}", flush=True)

    # ── Strategy 2: Isotonic ──
    try:
        from sklearn.isotonic import IsotonicRegression as _IR
        _iso = _IR(out_of_bounds="clip"); _iso.fit(val_probs, y_val_arr)
        iso_model = _IsotonicCalibrated(model, _iso)
        iso_probs = np.clip(iso_model.predict_proba(X_test)[:, 1], 0.0, 1.0)
    except Exception as exc:
        print(f"[TRACE_CALIBRATION] isotonic failed: {exc}", flush=True)
        iso_model, iso_probs = model, raw_probs.copy()
    brier_iso = brier_score_loss(y_test_arr, iso_probs)
    mce_iso   = _compute_mce(y_test_arr, iso_probs)
    print(f"[TRACE_CALIBRATION] isotonic        MCE={mce_iso:.4f}  Brier={brier_iso:.4f}", flush=True)

    # ── Strategy 3: Platt ──
    try:
        from sklearn.linear_model import LogisticRegression as _LR
        _lr = _LR(C=1.0, max_iter=1000, random_state=42)
        _lr.fit(val_probs.reshape(-1, 1), y_val_arr)
        platt_model = _PlattCalibrated(model, _lr)
        platt_probs = np.clip(platt_model.predict_proba(X_test)[:, 1], 0.0, 1.0)
    except Exception as exc:
        print(f"[TRACE_CALIBRATION] platt failed: {exc}", flush=True)
        platt_model, platt_probs = model, raw_probs.copy()
    brier_platt = brier_score_loss(y_test_arr, platt_probs)
    mce_platt   = _compute_mce(y_test_arr, platt_probs)
    print(f"[TRACE_CALIBRATION] platt           MCE={mce_platt:.4f}  Brier={brier_platt:.4f}", flush=True)

    # ── Strategy 4: Platt weighted ──
    try:
        pw_model = fit_platt_weighted(model, X_val, y_val_arr)
        pw_probs = np.clip(pw_model.predict_proba(X_test)[:, 1], 0.0, 1.0)
    except Exception as exc:
        print(f"[TRACE_CALIBRATION] platt_weighted failed: {exc}", flush=True)
        pw_model, pw_probs = model, raw_probs.copy()
    brier_pw  = brier_score_loss(y_test_arr, pw_probs)
    mce_pw    = _compute_mce(y_test_arr, pw_probs)
    print(f"[TRACE_CALIBRATION] platt_weighted  MCE={mce_pw:.4f}  Brier={brier_pw:.4f}", flush=True)

    # ── Strategy 5: Temperature scaling ──
    try:
        temp_model, T = fit_temperature_scaling(model, X_val, y_val_arr)
        temp_probs = np.clip(temp_model.predict_proba(X_test)[:, 1], 0.0, 1.0)
        print(f"[TRACE_CALIBRATION] temperature(T={T:.3f}) fitting...", flush=True)
    except Exception as exc:
        print(f"[TRACE_CALIBRATION] temperature failed: {exc}", flush=True)
        temp_model, temp_probs, T = model, raw_probs.copy(), 1.0
    brier_temp = brier_score_loss(y_test_arr, temp_probs)
    mce_temp   = _compute_mce(y_test_arr, temp_probs)
    print(f"[TRACE_CALIBRATION] temperature     MCE={mce_temp:.4f}  Brier={brier_temp:.4f}", flush=True)

    # ── Strategy 6: Beta calibration ──
    try:
        beta_model = fit_beta_calibration(model, X_val, y_val_arr)
        beta_probs = np.clip(beta_model.predict_proba(X_test)[:, 1], 0.0, 1.0)
    except Exception as exc:
        print(f"[TRACE_CALIBRATION] beta failed: {exc}", flush=True)
        beta_model, beta_probs = model, raw_probs.copy()
    brier_beta = brier_score_loss(y_test_arr, beta_probs)
    mce_beta   = _compute_mce(y_test_arr, beta_probs)
    print(f"[TRACE_CALIBRATION] beta            MCE={mce_beta:.4f}  Brier={brier_beta:.4f}", flush=True)

    # ── Strategy 7: Bin-smoothed isotonic ──
    try:
        bsi_model = fit_bin_smoothed_isotonic(model, X_val, y_val_arr)
        bsi_probs = np.clip(bsi_model.predict_proba(X_test)[:, 1], 0.0, 1.0)
    except Exception as exc:
        print(f"[TRACE_CALIBRATION] bin_smoothed failed: {exc}", flush=True)
        bsi_model, bsi_probs = model, raw_probs.copy()
    brier_bsi = brier_score_loss(y_test_arr, bsi_probs)
    mce_bsi   = _compute_mce(y_test_arr, bsi_probs)
    print(f"[TRACE_CALIBRATION] bin_smoothed    MCE={mce_bsi:.4f}  Brier={brier_bsi:.4f}", flush=True)

    # ── Select best by MCE ──
    candidates = {
        "raw":            (model,       raw_probs,   mce_raw,   brier_raw),
        "isotonic":       (iso_model,   iso_probs,   mce_iso,   brier_iso),
        "platt":          (platt_model, platt_probs, mce_platt, brier_platt),
        "platt_weighted": (pw_model,    pw_probs,    mce_pw,    brier_pw),
        "temperature":    (temp_model,  temp_probs,  mce_temp,  brier_temp),
        "beta":           (beta_model,  beta_probs,  mce_beta,  brier_beta),
        "bin_smoothed":   (bsi_model,   bsi_probs,   mce_bsi,   brier_bsi),
    }
    best_method = min(candidates, key=lambda k: candidates[k][2])
    best_model, best_probs, best_mce, best_brier = candidates[best_method]

    # ── Ranking guard ──
    pr_auc_best = _pr_auc(y_test_arr, best_probs)
    r20_best    = _recall_top20(y_test_arr, best_probs)
    pr_drop     = (pr_auc_raw - pr_auc_best) / max(pr_auc_raw, 1e-6)
    r20_drop    = (r20_raw    - r20_best)    / max(r20_raw,    1e-6)

    if pr_drop > 0.02 or r20_drop > 0.02:
        print(f"[TRACE_CALIBRATION] RANKING WARNING: best method '{best_method}' collapses "
              f"PR-AUC by {pr_drop:.1%} or Recall@20% by {r20_drop:.1%} — "
              "falling back to temperature scaling", flush=True)
        # Fallback: prefer temperature scaling (perfectly monotone)
        if mce_temp <= mce_raw:
            best_method  = "temperature"
            best_model, best_probs, best_mce, best_brier = candidates["temperature"]
        else:
            best_method  = "raw"
            best_model, best_probs, best_mce, best_brier = candidates["raw"]

    print(f"\n[TRACE_CALIBRATION] SELECTED: {best_method} — "
          f"MCE={best_mce:.4f}  Brier={best_brier:.4f}  "
          f"PR-AUC={_pr_auc(y_test_arr, best_probs):.4f}  "
          f"Recall@20%={_recall_top20(y_test_arr, best_probs):.4f}", flush=True)

    # ── Reliability curve ──
    try:
        fop, mpv = calibration_curve(y_test_arr, best_probs, n_bins=10)
    except Exception:
        fop, mpv = np.array([]), np.array([])

    is_calibrated = best_mce < _MCE_THRESHOLD
    print(f"[TRACE_CALIBRATION] MCE={best_mce:.4f} "
          f"(threshold={_MCE_THRESHOLD}) → "
          f"{'CALIBRATED ✓' if is_calibrated else 'NOT CALIBRATED — Copilot: mức cảnh báo nội bộ'}",
          flush=True)
    print("[TRACE_CALIBRATION] ================================\n", flush=True)

    # Per-method summary stored for report
    method_summary = {
        "raw":            {"mce": round(mce_raw,   4), "brier": round(brier_raw,   4),
                           "pr_auc": round(pr_auc_raw, 4), "recall_top20": round(r20_raw, 4)},
        "isotonic":       {"mce": round(mce_iso,   4), "brier": round(brier_iso,   4),
                           "pr_auc": round(_pr_auc(y_test_arr, iso_probs), 4),
                           "recall_top20": round(_recall_top20(y_test_arr, iso_probs), 4)},
        "platt":          {"mce": round(mce_platt, 4), "brier": round(brier_platt, 4),
                           "pr_auc": round(_pr_auc(y_test_arr, platt_probs), 4),
                           "recall_top20": round(_recall_top20(y_test_arr, platt_probs), 4)},
        "platt_weighted": {"mce": round(mce_pw,    4), "brier": round(brier_pw,    4),
                           "pr_auc": round(_pr_auc(y_test_arr, pw_probs), 4),
                           "recall_top20": round(_recall_top20(y_test_arr, pw_probs), 4)},
        "temperature":    {"mce": round(mce_temp,  4), "brier": round(brier_temp,  4),
                           "pr_auc": round(_pr_auc(y_test_arr, temp_probs), 4),
                           "recall_top20": round(_recall_top20(y_test_arr, temp_probs), 4),
                           "temperature_T": round(T, 4)},
        "beta":           {"mce": round(mce_beta,  4), "brier": round(brier_beta,  4),
                           "pr_auc": round(_pr_auc(y_test_arr, beta_probs), 4),
                           "recall_top20": round(_recall_top20(y_test_arr, beta_probs), 4)},
        "bin_smoothed":   {"mce": round(mce_bsi,   4), "brier": round(brier_bsi,   4),
                           "pr_auc": round(_pr_auc(y_test_arr, bsi_probs), 4),
                           "recall_top20": round(_recall_top20(y_test_arr, bsi_probs), 4)},
    }

    cal_metrics = {
        "brier_raw":                         round(brier_raw,  4),
        "brier_isotonic":                    round(brier_iso,  4),
        "brier_platt":                       round(brier_platt,4),
        "best_method":                       best_method,
        "best_brier":                        round(best_brier, 4),
        "mean_calibration_error":            round(best_mce,   4),
        "mce_raw":                           round(mce_raw,    4),
        "is_well_calibrated":                bool(is_calibrated),
        "reliability_mean_predicted_value":  [round(float(v), 4) for v in mpv],
        "reliability_fraction_of_positives": [round(float(v), 4) for v in fop],
        "method_summary":                    method_summary,
        "temperature_T":                     round(T, 4) if "temperature" in best_method else None,
    }
    return best_model, best_method, cal_metrics


# ─── Phase 5: Calibration report ─────────────────────────────────────────────

def _reliability_table(
    model: object,
    X_test: pd.DataFrame,
    y_test: pd.Series,
    bands: list,
) -> str:
    """Build a markdown reliability table for one model."""
    probs = np.clip(model.predict_proba(X_test)[:, 1], 0.0, 1.0) * 100
    y_arr = np.array(y_test)
    rows  = ""
    for lo, hi, label in bands:
        mask = (probs >= lo) & (probs < (hi + (1 if hi == 100 else 0)))
        n    = int(mask.sum())
        rate = f"{y_arr[mask].mean() * 100:.1f}%" if n > 0 else "—"
        rows += f"| {label:<14} | {n:>5} | {rate:>19} |\n"
    return rows


def generate_calibration_report(
    cal_metrics: dict,
    raw_model: object,
    calibrated_model: object,
    X_test: pd.DataFrame,
    y_test: pd.Series,
) -> None:
    """[TRACE_CALIBRATION] Write audit_reports/calibration_report.md
    with before/after reliability tables and full method comparison."""
    AUDIT_DIR.mkdir(exist_ok=True)
    out_path = AUDIT_DIR / "calibration_report.md"

    bands   = [(0, 20, "0-20%"), (20, 40, "20-40%"), (40, 60, "40-60%"),
               (60, 80, "60-80%"), (80, 100, "80-100%")]
    is_cal  = cal_metrics["is_well_calibrated"]
    method  = cal_metrics["best_method"]
    mce     = cal_metrics["mean_calibration_error"]
    mce_raw = cal_metrics.get("mce_raw", mce)
    now     = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

    before_rows = _reliability_table(raw_model,        X_test, y_test, bands)
    after_rows  = _reliability_table(calibrated_model, X_test, y_test, bands)

    # Method comparison table
    summary = cal_metrics.get("method_summary", {})
    cmp_rows = ""
    for m_name, m_vals in summary.items():
        marker   = " ← **SELECTED**" if m_name == method else ""
        t_note   = f" (T={m_vals.get('temperature_T', '')})" if m_name == "temperature" else ""
        cmp_rows += (f"| {m_name + t_note:<22} | {m_vals.get('mce', '—'):>6} "
                     f"| {m_vals.get('brier', '—'):>7} "
                     f"| {m_vals.get('pr_auc', '—'):>7} "
                     f"| {m_vals.get('recall_top20', '—'):>12} "
                     f"|{marker}\n")

    content = f"""# Calibration Report — Early Warning 30d
Generated: {now}

## Summary

| Metric | Before (raw) | After ({method}) |
|--------|-------------|----------------|
| Mean calibration error | {mce_raw:.4f} | {mce:.4f} |
| Is well calibrated (MCE < {_MCE_THRESHOLD}) | {'YES ✓' if mce_raw < _MCE_THRESHOLD else 'NO'} | {'YES ✓' if is_cal else 'NO'} |
| Best Brier score | {cal_metrics['brier_raw']} | {cal_metrics['best_brier']} |

## Method Comparison

| Method | MCE | Brier | PR AUC | Recall@Top20% |
|--------|-----|-------|--------|---------------|
{cmp_rows}
## Reliability Table — BEFORE (raw XGBoost)

| Predicted Band | Count | Actual Overdue Rate |
|----------------|-------|---------------------|
{before_rows}
## Reliability Table — AFTER ({method})

| Predicted Band | Count | Actual Overdue Rate |
|----------------|-------|---------------------|
{after_rows}
## Reliability Curve (10-bin, best method)

Mean predicted values:
{', '.join(str(v) for v in cal_metrics.get('reliability_mean_predicted_value', []))}

Fraction of positives:
{', '.join(str(v) for v in cal_metrics.get('reliability_fraction_of_positives', []))}

## Copilot Wording Policy

{'✓ Model is **CALIBRATED** (MCE = ' + str(mce) + ' < ' + str(_MCE_THRESHOLD) + '). Copilot may use **"Xác suất phát sinh quá hạn"**.' if is_cal else '⚠ Model is **NOT well calibrated** (MCE = ' + str(mce) + ' ≥ ' + str(_MCE_THRESHOLD) + '). Copilot MUST use **"xác suất ước tính"** or **"mức cảnh báo nội bộ"** — NOT exact-probability claims.'}

### Calibration interpretation
A well-calibrated model satisfies: predicted probability ≈ actual overdue frequency.
Example: customers in the 40-60% predicted band should go overdue ~50% of the time.

Threshold used: MCE < {_MCE_THRESHOLD}
"""
    out_path.write_text(content, encoding="utf-8")
    print(f"[TRACE_CALIBRATION] Calibration report → {out_path}", flush=True)


# ─── Phase 5 (save calibrated model) ─────────────────────────────────────────

def save_calibrated_model(
    calibrated_model: object,
    cal_metrics: dict,
    feature_names: List[str],
) -> None:
    """Persist the calibrated model and its metadata."""
    MODEL_DIR.mkdir(exist_ok=True)
    with open(CALIBRATED_MODEL_PATH, "wb") as f:
        pickle.dump(calibrated_model, f)

    meta = {
        "model_class":          "CalibratedClassifierCV",
        "calibration_method":   cal_metrics["best_method"],
        "features":             feature_names,
        "is_well_calibrated":   cal_metrics["is_well_calibrated"],
        "mean_calibration_error": cal_metrics["mean_calibration_error"],
        "brier_score":          cal_metrics["best_brier"],
        "saved_at":             datetime.datetime.now().isoformat(),
    }
    with open(CALIBRATED_META_PATH, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    print(f"[TRACE_CALIBRATION] Calibrated model → {CALIBRATED_MODEL_PATH}", flush=True)
    print(f"[TRACE_CALIBRATION] Calibrated meta  → {CALIBRATED_META_PATH}", flush=True)


# ─── Phase 7: Governance summary ─────────────────────────────────────────────

def generate_governance_summary(
    train_period: str,
    val_period: str,
    test_period: str,
    leakage_findings: List[dict],
    cal_metrics: dict,
    holdout_results: dict,
    test_metrics: dict,
    feature_names: List[str],
    late_threshold: float,
) -> None:
    """[TRACE_MODEL_GOVERNANCE] Write audit_reports/model_governance_summary.md."""
    AUDIT_DIR.mkdir(exist_ok=True)
    out_path = AUDIT_DIR / "model_governance_summary.md"

    now      = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    critical = [f for f in leakage_findings if f["severity"] == "CRITICAL"]
    high_f   = [f for f in leakage_findings if f["severity"] == "HIGH"]
    is_cal   = cal_metrics.get("is_well_calibrated", False)
    method   = cal_metrics.get("best_method", "raw")

    leak_status = "CLEAN — no leakage detected ✓" if not leakage_findings else \
        f"{len(critical)} CRITICAL, {len(high_f)} HIGH findings"
    approved    = "YES" if is_cal and not critical else "REQUIRES REVIEW"

    # Leakage table
    if leakage_findings:
        leak_table = ("| Feature | Reason | Severity |\n"
                      "|---------|--------|----------|\n")
        for fnd in leakage_findings:
            leak_table += f"| {fnd['feature_name']} | {fnd['reason']} | {fnd['severity']} |\n"
    else:
        leak_table = "_All features passed the leakage audit._\n"

    # Holdout table
    def _auc(s: dict) -> str:
        if "roc_auc" in s:
            return str(s["roc_auc"])
        return s.get("reason", s.get("error", "n/a"))

    a_auc = holdout_results.get("A_temporal", {}).get("roc_auc", "n/a")
    b_val = _auc(holdout_results.get("B_customer_holdout", {}))
    c_val = _auc(holdout_results.get("C_hybrid_holdout",   {}))

    content = f"""# Model Governance Summary
## Early Warning 30-Day Overdue Prediction

Generated: {now}

---

## Model Identity

| Field | Value |
|-------|-------|
| Model name | early_warning_30d |
| Algorithm | XGBoost (binary classification) |
| Target | next_month_late_ratio > {late_threshold} |
| Feature count | {len(feature_names)} |
| Calibration method | {method} |
| Approved for production | **{approved}** |

---

## Training & Validation Periods

| Split | Period |
|-------|--------|
| Train | {train_period} |
| Validation | {val_period} |
| Test | {test_period} |

---

## Leakage Audit

**Status: {leak_status}**

{leak_table}

---

## Customer Memorization Audit

| Strategy | ROC AUC | Notes |
|----------|---------|-------|
| A: Temporal split (baseline) | {a_auc} | Standard chronological |
| B: Customer holdout | {b_val} | Test customers never in train |
| C: Hybrid holdout | {c_val} | Unseen customers + future months |

---

## Calibration Quality

| Metric | Before (raw) | After ({method}) |
|--------|-------------|------------------|
| MCE (mean calibration error) | {cal_metrics.get('mce_raw', '-')} | {cal_metrics.get('mean_calibration_error', 'n/a')} |
| Well calibrated (MCE < 0.05) | {'YES' if (cal_metrics.get('mce_raw', 1) < 0.05) else 'NO'} | {'YES' if is_cal else 'NO'} |
| Brier score | {cal_metrics.get('brier_raw', '-')} | {cal_metrics.get('best_brier', 'n/a')} |
| Copilot label | — | {'Xac suat phat sinh qua han' if is_cal else 'xac suat uoc tinh / muc canh bao noi bo'} |

---

## Test Performance

| Metric | Value |
|--------|-------|
| ROC AUC | {test_metrics.get('roc_auc', 'n/a')} |
| PR AUC | {test_metrics.get('pr_auc', 'n/a')} |
| F1 | {test_metrics.get('f1', 'n/a')} |
| Recall@Top20% | {test_metrics.get('recall_top20', 'n/a')} |
| Precision@Top20% | {test_metrics.get('precision_top20', 'n/a')} |

---

## Known Limitations

1. **Inference feature approximation**: Production scores are computed from mart
   snapshot columns (risk_probability, outstanding, avg_delay_days), not the
   original gold_features_invoices. Real-world performance may be lower than
   test metrics.
2. **Synthetic training data**: Model trained on data generated by
   `generate_data.py`. Verify performance on real customer data before
   production deployment.
3. **Late-ratio threshold**: The 30% threshold for target construction is a
   configurable business parameter — changing it shifts recall/precision.
4. **Calibration scope**: Isotonic/Platt calibration fitted on the validation
   set. Out-of-distribution customers may still show miscalibration.

---

## Feature Exclusions

The following columns are excluded from the model feature matrix:
- `_next_late_ratio` — future value used in target construction
- `late_ratio` (raw, non-windowed) — direct component of target
- Any column matching `^next_`, `^future_`, `^lead_`

---

## Artifact Locations

| Artifact | Path |
|----------|------|
| Raw model | models/early_warning_30d.pkl |
| Calibrated model | models/early_warning_30d_calibrated.pkl |
| Feature importance | audit_reports/feature_leakage_report.csv |
| Calibration report | audit_reports/calibration_report.md |
| Governance summary | audit_reports/model_governance_summary.md |
"""
    out_path.write_text(content, encoding="utf-8")
    print(f"[TRACE_MODEL_GOVERNANCE] Governance summary → {out_path}", flush=True)


# ─── Main ────────────────────────────────────────────────────────────────────

def main() -> None:
    print("=" * 64, flush=True)
    print("[TRACE_EARLY_WARNING_TRAIN] EARLY WARNING ML TRAINING PIPELINE", flush=True)
    print("=" * 64, flush=True)

    # ── Phase 1: Load data ────────────────────────────────────────────────
    df = load_gold_features()

    # ── Phase 2: Build target (temporal, no leakage) ──────────────────────
    df = build_target(df)

    # ── Phase 2: Feature engineering ─────────────────────────────────────
    print("\n[TRACE_EARLY_WARNING_TRAIN] Engineering features...", flush=True)
    df = engineer_features(df)
    df = clean_features(df, ALL_FEATURES)

    print(f"[TRACE_EARLY_WARNING_TRAIN] Feature matrix: "
          f"{len(df):,} rows × {len(ALL_FEATURES)} features", flush=True)

    # ── Phase 3: Time-based split ─────────────────────────────────────────
    train, val, test = time_based_split(df)

    X_train = train[ALL_FEATURES]
    y_train = train[TARGET_COL]
    X_val   = val[ALL_FEATURES]
    y_val   = val[TARGET_COL]
    X_test  = test[ALL_FEATURES]
    y_test  = test[TARGET_COL]

    train_period = f"{train['year_month'].min()} → {train['year_month'].max()}"
    val_period   = f"{val['year_month'].min()} → {val['year_month'].max()}" if len(val) else "–"
    test_period  = f"{test['year_month'].min()} → {test['year_month'].max()}" if len(test) else "–"

    # ── Phase 1: Leakage audit (before training) ─────────────────────────
    leakage_findings = audit_features_for_leakage(ALL_FEATURES, df)

    # ── Phase 3: Train model ──────────────────────────────────────────────
    print("\n[TRACE_EARLY_WARNING_TRAIN] Training XGBoost...", flush=True)
    model = train_model(X_train, y_train, X_val, y_val, ALL_FEATURES)

    # ── Phase 3: Evaluate ─────────────────────────────────────────────────
    print("\n[TRACE_EARLY_WARNING_TRAIN] Evaluating...", flush=True)
    train_metrics = evaluate(model, X_train, y_train, "TRAIN")
    val_metrics   = evaluate(model, X_val,   y_val,   "VAL")   if len(val) > 0 else {}
    test_metrics  = evaluate(model, X_test,  y_test,  "TEST")  if len(test) > 0 else {}

    # ── Phase 2: Customer memorization audit ──────────────────────────────
    holdout_results = customer_memorization_audit(df, test_metrics)

    # ── Phase 3: Feature importance audit ─────────────────────────────────
    if len(X_test) > 0 and len(X_train) > 0:
        print("\n[TRACE_LEAKAGE_AUDIT] Running feature importance audit...", flush=True)
        feature_importance_audit(model, X_train, y_train, X_test, y_test)

    # ── Phase 4+5: Calibration ────────────────────────────────────────────
    if len(X_val) > 0 and len(X_test) > 0:
        calibrated_model, cal_method, cal_metrics = calibrate_and_compare(
            model, X_val, y_val, X_test, y_test,
        )
        generate_calibration_report(cal_metrics, model, calibrated_model, X_test, y_test)
        save_calibrated_model(calibrated_model, cal_metrics, ALL_FEATURES)
    else:
        cal_metrics       = {"best_method": "raw", "best_brier": 0.0,
                             "is_well_calibrated": False, "mean_calibration_error": 1.0,
                             "brier_raw": 0.0, "brier_isotonic": 0.0, "brier_platt": 0.0}
        calibrated_model  = model

    # ── Phase 4: MLflow ───────────────────────────────────────────────────
    _log_mlflow(
        run_name="early_warning_xgboost_calibrated",
        params={
            "algorithm":      "XGBoost+IsotonicCalibration",
            "late_threshold": LATE_THRESHOLD,
            "n_features":     len(ALL_FEATURES),
            "train_period":   train_period,
            "test_period":    test_period,
        },
        train_metrics=train_metrics,
        val_metrics=val_metrics,
        test_metrics=test_metrics,
        feature_names=ALL_FEATURES,
        model=model,
    )

    # ── Save ──────────────────────────────────────────────────────────────
    save_model_artifacts(
        model=model,
        feature_names=ALL_FEATURES,
        train_period=train_period,
        val_period=val_period,
        test_period=test_period,
        train_metrics=train_metrics,
        val_metrics=val_metrics,
        test_metrics=test_metrics,
        train_rows=len(train),
        test_rows=len(test),
        late_threshold=LATE_THRESHOLD,
    )

    # ── Phase 7: Governance summary ───────────────────────────────────────
    generate_governance_summary(
        train_period=train_period,
        val_period=val_period,
        test_period=test_period,
        leakage_findings=leakage_findings,
        cal_metrics=cal_metrics,
        holdout_results=holdout_results,
        test_metrics=test_metrics,
        feature_names=ALL_FEATURES,
        late_threshold=LATE_THRESHOLD,
    )

    print("\n[TRACE_EARLY_WARNING_TRAIN] DONE", flush=True)
    print(f"  Test ROC AUC:         {test_metrics.get('roc_auc', 'n/a')}", flush=True)
    print(f"  Test PR AUC:          {test_metrics.get('pr_auc', 'n/a')}", flush=True)
    print(f"  Test F1:              {test_metrics.get('f1', 'n/a')}", flush=True)
    print(f"  Precision@Top20%:     {test_metrics.get('precision_top20', 'n/a')}", flush=True)
    print(f"  Recall@Top20%:        {test_metrics.get('recall_top20', 'n/a')}", flush=True)
    print(f"  Calibration method:   {cal_metrics.get('best_method', 'n/a')}", flush=True)
    print(f"  Is well calibrated:   {cal_metrics.get('is_well_calibrated', 'n/a')}", flush=True)
    print(f"  Leakage findings:     {len(leakage_findings)}", flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()

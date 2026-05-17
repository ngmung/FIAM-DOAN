import os
import json
import joblib
import numpy as np
import pandas as pd
from pyspark.sql import SparkSession
from sklearn.ensemble import RandomForestClassifier
from sklearn.dummy import DummyClassifier
from sklearn.metrics import (
    classification_report, roc_auc_score,
    confusion_matrix, precision_recall_fscore_support
)
from sklearn.model_selection import cross_val_score

IN_PATH = "data/modeling/modeling_dataset_v2"
MODEL_PATH = "models/low_collection_model_v2.pkl"
META_PATH = "models/low_collection_model_v2_meta.json"

# Bộ 10 features tốt nhất — CV AUC 0.639
# Đã loại bỏ: raw values trùng với log, cum features, lag_3 ít signal
FEATURE_COLS = [
    "log_total_sales",
    "log_total_payment",
    "payment_ratio",
    "payment_ratio_3m_capped",
    "months_no_payment_3m",
    "gap_3m_avg",
    "payment_lag_1",
    "sales_lag_1",
    "invoice_count",
    "log_collection_gap_pos",
]

TARGET_COL = "label_next_low_collection"
THRESHOLD = 0.5


def main():
    spark = SparkSession.builder.master("local[*]").appName("train_model_v2").getOrCreate()

    df = spark.read.parquet(IN_PATH)
    required_cols = ["month", "snapshot_date", TARGET_COL] + FEATURE_COLS
    missing_cols = [c for c in required_cols if c not in df.columns]
    if missing_cols:
        raise ValueError(f"Missing required columns: {missing_cols}")

    pdf = df.select(required_cols).toPandas()
    pdf["snapshot_date"] = pd.to_datetime(pdf["snapshot_date"], errors="coerce")
    pdf["month"] = pdf["month"].astype(str)

    # H5: Log bất kỳ NaN/Inf nào xuất hiện sau coerce — đây là dấu hiệu dữ liệu gold bị lỗi
    for c in FEATURE_COLS:
        raw   = pdf[c].copy()
        coerced = pd.to_numeric(raw, errors="coerce")
        n_nan = int(coerced.isna().sum())
        n_inf = int(np.isinf(coerced.fillna(0)).sum())
        if n_nan > 0 or n_inf > 0:
            print(f"[train_model_v2] WARN: feature '{c}' — NaN={n_nan}, Inf={n_inf} "
                  f"(sẽ điền 0.0 — kiểm tra gold pipeline)", flush=True)
        pdf[c] = coerced.replace([np.inf, -np.inf], np.nan).fillna(0.0)
    pdf[TARGET_COL] = pd.to_numeric(pdf[TARGET_COL], errors="coerce").fillna(0).astype(int)
    pdf = pdf.dropna(subset=["snapshot_date"]).copy()
    pdf = pdf.sort_values("snapshot_date").reset_index(drop=True)

    # Time-based split — KHÔNG dùng random split
    # Train: tháng 1-9/2025 | Test: tháng 10-11/2025
    train_df = pdf[pdf["snapshot_date"] <= pd.Timestamp("2025-09-30")].copy()
    test_df  = pdf[pdf["snapshot_date"] >= pd.Timestamp("2025-10-01")].copy()

    if train_df.empty or test_df.empty:
        raise ValueError("Train hoặc Test set rỗng. Kiểm tra lại snapshot_date.")

    # H6: Verify no date overlap between train and test
    _train_max = train_df["snapshot_date"].max()
    _test_min  = test_df["snapshot_date"].min()
    if _train_max >= _test_min:
        raise ValueError(
            f"[H6] Temporal leakage: train max={_train_max} >= test min={_test_min}. "
            "Điều chỉnh lại train/test cutoff."
        )

    print("=== TRAIN / TEST SIZE ===")
    print(f"Train rows: {len(train_df)}  |  months: {sorted(train_df['month'].unique())}")
    print(f"Test rows:  {len(test_df)}   |  months: {sorted(test_df['month'].unique())}")

    print("\n=== LABEL DISTRIBUTION ===")
    print("Train:")
    print(train_df[TARGET_COL].value_counts(normalize=True).sort_index())
    print("Test:")
    print(test_df[TARGET_COL].value_counts(normalize=True).sort_index())

    X_train = train_df[FEATURE_COLS]
    y_train = train_df[TARGET_COL]
    X_test  = test_df[FEATURE_COLS]
    y_test  = test_df[TARGET_COL]

    RF_PARAMS = dict(
        n_estimators=200,
        max_depth=4,
        min_samples_leaf=5,
        class_weight="balanced",
        random_state=42
    )

    # ── Ablation Study ────────────────────────────────────────────────
    print("\n=== ABLATION STUDY (CV AUC trên train) ===")
    ablation = {}

    # Baseline random
    dummy = DummyClassifier(strategy="stratified", random_state=42)
    ablation["1. Baseline (random)"] = cross_val_score(
        dummy, X_train, y_train, cv=5, scoring="roc_auc"
    ).mean()

    # Static only
    static_feat = ["log_total_sales", "log_total_payment", "payment_ratio", "invoice_count"]
    ablation["2. Static only"] = cross_val_score(
        RandomForestClassifier(**RF_PARAMS), train_df[static_feat], y_train, cv=5, scoring="roc_auc"
    ).mean()

    # Time-series only
    ts_feat = ["gap_3m_avg", "payment_lag_1", "sales_lag_1",
               "months_no_payment_3m", "log_collection_gap_pos"]
    ablation["3. Time-series only"] = cross_val_score(
        RandomForestClassifier(**RF_PARAMS), train_df[ts_feat], y_train, cv=5, scoring="roc_auc"
    ).mean()

    # Full model
    ablation["4. Full model (10 features)"] = cross_val_score(
        RandomForestClassifier(**RF_PARAMS), X_train, y_train, cv=5, scoring="roc_auc"
    ).mean()

    for name, auc in sorted(ablation.items()):
        print(f"  {name:35s}: {auc:.3f}")

    # ── Train final model ─────────────────────────────────────────────
    model = RandomForestClassifier(**RF_PARAMS)
    model.fit(X_train, y_train)

    cv_scores = cross_val_score(model, X_train, y_train, cv=5, scoring="roc_auc")
    print(f"\n=== CROSS-VALIDATION AUC (5-fold) ===")
    print(f"Scores: {[round(s, 3) for s in cv_scores]}")
    print(f"Mean: {cv_scores.mean():.3f} ± {cv_scores.std():.3f}")

    test_probs = model.predict_proba(X_test)[:, 1]
    test_preds = (test_probs >= THRESHOLD).astype(int)

    print("\n=== CLASSIFICATION REPORT ===")
    print(classification_report(y_test, test_preds, digits=4))

    print("=== CONFUSION MATRIX ===")
    print(confusion_matrix(y_test, test_preds))

    try:
        auc = roc_auc_score(y_test, test_probs)
        print(f"\n=== ROC-AUC (test) === {round(float(auc), 6)}")
    except Exception:
        auc = None
        print("ROC-AUC could not be computed.")

    precision, recall, f1, _ = precision_recall_fscore_support(
        y_test, test_preds, average="binary", zero_division=0
    )

    # Feature importance
    importance = pd.DataFrame({
        "feature": FEATURE_COLS,
        "importance": model.feature_importances_
    }).sort_values("importance", ascending=False)
    print("\n=== FEATURE IMPORTANCE ===")
    print(importance.to_string(index=False))

    # Save model
    os.makedirs("models", exist_ok=True)
    joblib.dump(model, MODEL_PATH)

    meta = {
        "model_name": "low_collection_model_v2",
        "model_type": "RandomForestClassifier",
        "target_col": TARGET_COL,
        "label_definition": "payment_ratio_capped tháng T+1 < 0.5",
        "feature_cols": FEATURE_COLS,
        "threshold": THRESHOLD,
        "train_end_date": "2025-09-30",
        "test_start_date": "2025-10-01",
        "train_rows": int(len(train_df)),
        "test_rows": int(len(test_df)),
        "cv_auc_mean": float(cv_scores.mean()),
        "cv_auc_std": float(cv_scores.std()),
        "roc_auc": None if auc is None else float(auc),
        "precision": float(precision),
        "recall": float(recall),
        "f1": float(f1),
        "ablation": {k: round(v, 3) for k, v in ablation.items()},
    }

    with open(META_PATH, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    print(f"\nSaved model to {MODEL_PATH}")
    print(f"Saved metadata to {META_PATH}")
    spark.stop()


if __name__ == "__main__":
    main()
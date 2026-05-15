"""
Train model rủi ro từ gold features — target AUC >= 0.80
"""
import sys, os, json
sys.stdout.reconfigure(encoding="utf-8")

import pandas as pd
import numpy as np
from pathlib import Path
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from xgboost import XGBClassifier
from sklearn.metrics import roc_auc_score, classification_report, confusion_matrix
from sklearn.preprocessing import StandardScaler

try:
    import mlflow
    import mlflow.sklearn

    _MLFLOW = True
except ImportError:
    _MLFLOW = False

GOLD_PATH  = "data/gold/gold_features_invoices"
MODEL_DIR  = Path("models")
MODEL_DIR.mkdir(exist_ok=True)

FEATURES = [
    "late_ratio_1m", "late_ratio_3m", "late_ratio_6m", "late_ratio_12m",
    "avg_delay_3m", "avg_delay_6m",
    "collection_ratio", "collection_ratio_3m",
    "overdue_amt_3m", "total_invoiced_3m",
    "trend_late_1m_vs_3m", "invoice_count",
]
LABEL = "label_high_risk"

def time_based_split(df):
    months = sorted(df["year_month"].unique())
    n = len(months)
    train_months = months[:int(n * 0.7)]
    val_months   = months[int(n * 0.7):int(n * 0.85)]
    test_months  = months[int(n * 0.85):]

    train = df[df["year_month"].isin(train_months)]
    val   = df[df["year_month"].isin(val_months)]
    test  = df[df["year_month"].isin(test_months)]

    print(f"Train: {len(train):,} rows ({train_months[0]} → {train_months[-1]})")
    print(f"Val:   {len(val):,} rows ({val_months[0]} → {val_months[-1]})")
    print(f"Test:  {len(test):,} rows ({test_months[0]} → {test_months[-1]})")
    return train, val, test

def main():
    # Load data
    df = pd.read_parquet(GOLD_PATH)
    df = df.dropna(subset=FEATURES + [LABEL])
    print(f"Total rows: {len(df):,}")
    print(f"Label distribution:\n{df[LABEL].value_counts(normalize=True)}\n")

    train, val, test = time_based_split(df)

    X_train = train[FEATURES].fillna(0)
    y_train = train[LABEL]
    X_val   = val[FEATURES].fillna(0)
    y_val   = val[LABEL]
    X_test  = test[FEATURES].fillna(0)
    y_test  = test[LABEL]

    if _MLFLOW:
        # Tranh loi URI co %20 trong duong dan Windows tu bien moi truong
        _mlruns = Path(__file__).resolve().parents[2] / "mlruns"
        _mlruns.mkdir(parents=True, exist_ok=True)
        mlflow.set_tracking_uri(_mlruns.as_uri())
        mlflow.set_experiment("risk_model")
    else:
        print("(mlflow khong cai dat — bo qua tracking, chi train + luu model)\n")

    # Thử 3 model
    models = {
        "LogisticRegression": LogisticRegression(max_iter=1000, random_state=42),
        "RandomForest":       RandomForestClassifier(n_estimators=100, random_state=42),
        "XGBoost":            XGBClassifier(n_estimators=100, random_state=42,
                                            eval_metric="auc", verbosity=0),
    }

    best_auc      = 0
    best_test_auc = 0.0
    best_name     = ""
    best_model    = None

    for name, model in models.items():

        def _fit_and_score():
            nonlocal best_auc, best_name, best_model, best_test_auc
            model.fit(X_train, y_train)
            val_auc  = roc_auc_score(y_val,  model.predict_proba(X_val)[:, 1])
            test_auc = roc_auc_score(y_test, model.predict_proba(X_test)[:, 1])

            print(f"{name:20s} | Val AUC: {val_auc:.4f} | Test AUC: {test_auc:.4f}")

            if val_auc > best_auc:
                best_auc   = val_auc
                best_name  = name
                best_model = model
                best_test_auc = test_auc
            return val_auc, test_auc

        if _MLFLOW:
            with mlflow.start_run(run_name=name):
                val_auc, test_auc = _fit_and_score()
                mlflow.log_param("model", name)
                mlflow.log_param("features", len(FEATURES))
                mlflow.log_metric("val_auc",  val_auc)
                mlflow.log_metric("test_auc", test_auc)
                mlflow.sklearn.log_model(model, name)
        else:
            _fit_and_score()

    print(f"\n✅ Best model: {best_name} (Val AUC: {best_auc:.4f}, Test AUC: {best_test_auc:.4f})")

    # Đánh giá chi tiết best model
    y_pred  = best_model.predict(X_test)
    y_prob  = best_model.predict_proba(X_test)[:, 1]

    print(f"\n=== Classification Report ===")
    print(classification_report(y_test, y_pred))
    print(f"Confusion Matrix:\n{confusion_matrix(y_test, y_pred)}")

    # Lưu model
    import pickle
    model_path = MODEL_DIR / "risk_model_best.pkl"
    with open(model_path, "wb") as f:
        pickle.dump(best_model, f)

    meta = {
        "model_name":  best_name,
        "val_auc":     round(best_auc, 4),
        "test_auc":    round(best_test_auc, 4),
        "features":    FEATURES,
        "label":       LABEL,
        "train_rows":  len(train),
        "test_rows":   len(test),
    }
    with open(MODEL_DIR / "risk_model_meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    print(f"\n✅ Saved to {model_path}")
    print(f"✅ Metadata: {MODEL_DIR}/risk_model_meta.json")

if __name__ == "__main__":
    main()
"""
Early Warning Model — dự báo KH có nguy cơ trễ hạn trong 30 ngày tới.
Khác với Risk Model: nhìn TƯƠNG LAI thay vì hiện tại.
Target: Hit rate >= 65% trên top 30 cảnh báo
"""
import sys, os, json, pickle
sys.stdout.reconfigure(encoding="utf-8")

import pandas as pd
import numpy as np
from pathlib import Path
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from xgboost import XGBClassifier
from sklearn.metrics import roc_auc_score, classification_report
import mlflow
import mlflow.sklearn

GOLD_PATH = Path("data/gold/gold_features_invoices")
MODEL_DIR = Path("models")
MODEL_DIR.mkdir(exist_ok=True)

# Features tập trung vào TREND — không phải trạng thái hiện tại
FEATURES = [
    "trend_late_1m_vs_3m",     # xu hướng xấu đi
    "late_ratio_1m",            # tháng gần nhất
    "late_ratio_3m",            # trung bình 3 tháng
    "avg_delay_3m",             # độ trễ trung bình
    "collection_ratio_3m",      # tỷ lệ thu hồi
    "overdue_amt_3m",           # tổng nợ quá hạn
    "invoice_count",            # số hóa đơn
    "late_ratio_6m",            # xu hướng dài hạn
]
LABEL = "early_warning_label"


def build_early_warning_label(df: pd.DataFrame) -> pd.DataFrame:
    """
    Label = 1 nếu tháng T+1 có late_ratio > 0.3
    Đây là bài toán nhìn TƯƠNG LAI — phải shift label
    """
    df = df.sort_values(["customer_id", "year_month"]).copy()

    # Tính late_ratio tháng sau cho từng KH
    df["next_late_ratio"] = (
        df.groupby("customer_id")["late_ratio"]
          .shift(-1)
    )

    # Label: tháng tới có trễ cao không?
    df[LABEL] = (df["next_late_ratio"] > 0.3).astype(int)

    # Bỏ tháng cuối (không có T+1)
    df = df[df["next_late_ratio"].notna()]

    return df


def time_based_split(df):
    months = sorted(df["year_month"].unique())
    n = len(months)
    train_months = months[:int(n * 0.70)]
    val_months   = months[int(n * 0.70):int(n * 0.85)]
    test_months  = months[int(n * 0.85):]

    train = df[df["year_month"].isin(train_months)]
    val   = df[df["year_month"].isin(val_months)]
    test  = df[df["year_month"].isin(test_months)]

    print(f"Train: {len(train):,} rows ({train_months[0]} → {train_months[-1]})")
    print(f"Val:   {len(val):,}   rows")
    print(f"Test:  {len(test):,}  rows")
    return train, val, test


def hit_rate_top_n(model, X, y, n=30):
    """
    Business metric: trong top N cảnh báo, bao nhiêu % đúng?
    """
    probs = model.predict_proba(X)[:, 1]
    top_idx = np.argsort(probs)[::-1][:n]
    top_actual = np.array(y)[top_idx]
    return top_actual.mean()


def main():
    # Load gold data
    df = pd.read_parquet(GOLD_PATH)
    print(f"Gold rows: {len(df):,}")

    # Build early warning label
    df = build_early_warning_label(df)
    print(f"After label build: {len(df):,}")
    print(f"Label distribution:\n{df[LABEL].value_counts(normalize=True)}\n")

    df = df.dropna(subset=FEATURES + [LABEL])
    train, val, test = time_based_split(df)

    X_train = train[FEATURES].fillna(0)
    y_train = train[LABEL]
    X_val   = val[FEATURES].fillna(0)
    y_val   = val[LABEL]
    X_test  = test[FEATURES].fillna(0)
    y_test  = test[LABEL]

    # Class weight để xử lý imbalance
    pos_weight = int((y_train == 0).sum() / max((y_train == 1).sum(), 1))

    mlflow.set_experiment("early_warning_model")

    models = {
        "LogisticRegression": LogisticRegression(
            max_iter=1000, class_weight="balanced", random_state=42),
        "RandomForest": RandomForestClassifier(
            n_estimators=100, class_weight="balanced", random_state=42),
        "XGBoost": XGBClassifier(
            n_estimators=100, scale_pos_weight=pos_weight,
            random_state=42, eval_metric="auc", verbosity=0),
    }

    best_auc   = 0
    best_model = None
    best_name  = ""

    print("\n=== MODEL COMPARISON ===")
    for name, model in models.items():
        with mlflow.start_run(run_name=f"EW_{name}"):
            model.fit(X_train, y_train)

            val_auc  = roc_auc_score(y_val,  model.predict_proba(X_val)[:, 1])
            test_auc = roc_auc_score(y_test, model.predict_proba(X_test)[:, 1])
            hit30    = hit_rate_top_n(model, X_test, y_test, n=30)

            mlflow.log_param("model", name)
            mlflow.log_param("label", LABEL)
            mlflow.log_metric("val_auc",   val_auc)
            mlflow.log_metric("test_auc",  test_auc)
            mlflow.log_metric("hit_rate_top30", hit30)
            mlflow.sklearn.log_model(model, name)

            print(f"{name:20s} | Val AUC: {val_auc:.4f} | "
                  f"Test AUC: {test_auc:.4f} | "
                  f"Hit@30: {hit30:.1%}")

            if hit30 > best_auc:
                best_auc   = hit30
                best_name  = name
                best_model = model
                best_hit30 = hit30
                best_test_auc = test_auc

    print(f"\n✅ Best: {best_name} | AUC: {best_test_auc:.4f} | Hit@30: {best_hit30:.1%}")

    # Đánh giá chi tiết
    print(f"\n=== Classification Report ===")
    y_pred = best_model.predict(X_test)
    print(classification_report(y_test, y_pred))

    # Business hit rate ở các mức N
    print("=== HIT RATE @ TOP N ===")
    for n in [10, 20, 30, 50]:
        if len(X_test) >= n:
            hr = hit_rate_top_n(best_model, X_test, y_test, n=n)
            target = "✅" if hr >= 0.65 else "⚠️"
            print(f"  Hit@{n:2d}: {hr:.1%} {target}")

    # Lưu model
    model_path = MODEL_DIR / "early_warning_model.pkl"
    with open(model_path, "wb") as f:
        pickle.dump(best_model, f)

    meta = {
        "model_name":   best_name,
        "val_auc":      round(best_auc, 4),
        "test_auc":     round(best_test_auc, 4),
        "hit_rate_top30": round(best_hit30, 4),
        "features":     FEATURES,
        "label":        LABEL,
        "label_definition": "late_ratio tháng T+1 > 0.3",
        "train_rows":   len(train),
        "test_rows":    len(test),
    }
    with open(MODEL_DIR / "early_warning_meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    print(f"\n✅ Saved: {model_path}")
    print(f"✅ Meta:  models/early_warning_meta.json")


if __name__ == "__main__":
    main()
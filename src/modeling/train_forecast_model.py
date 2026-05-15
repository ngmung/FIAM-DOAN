"""
Forecast Model — dự báo doanh thu tháng tới
Target: MAPE < 10%
"""
import sys, os, json, pickle
sys.stdout.reconfigure(encoding="utf-8")

import pandas as pd
import numpy as np
from pathlib import Path
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_percentage_error
import mlflow
import mlflow.sklearn

GOLD_PATH = Path("data/gold/gold_features_invoices")
MODEL_DIR = Path("models")
MODEL_DIR.mkdir(exist_ok=True)

FEATURES = [
    "total_invoiced_3m", "total_paid_3m",
    "collection_ratio_3m", "late_ratio_3m",
    "overdue_amt_3m", "invoice_count",
    "avg_delay_3m", "late_ratio_6m",
]

def build_forecast_dataset(df):
    """Tạo dataset dự báo: target = total_invoiced tháng T+1"""
    agg = df.groupby("year_month").agg(
        total_invoiced    =("total_invoiced",     "sum"),
        total_paid        =("total_paid",          "sum"),
        overdue_amt       =("overdue_amt_3m",      "mean"),
        late_ratio        =("late_ratio_3m",       "mean"),
        collection_ratio  =("collection_ratio_3m", "mean"),
        invoice_count     =("invoice_count",       "sum"),
        avg_delay         =("avg_delay_3m",        "mean"),
    ).reset_index().sort_values("year_month")

    # Lag features
    for lag in [1, 2, 3]:
        agg[f"revenue_lag_{lag}"] = agg["total_invoiced"].shift(lag)
        agg[f"paid_lag_{lag}"]    = agg["total_paid"].shift(lag)

    # Rolling features
    agg["revenue_roll3"] = agg["total_invoiced"].shift(1).rolling(3).mean()
    agg["revenue_roll6"] = agg["total_invoiced"].shift(1).rolling(6).mean()

    # Target: tháng tới
    agg["target_next_revenue"] = agg["total_invoiced"].shift(-1)

    # Seasonality
    agg["month_num"] = pd.to_datetime(
        agg["year_month"] + "-01"
    ).dt.month
    agg["is_q4"] = agg["month_num"].isin([10, 11, 12]).astype(int)

    agg = agg.dropna()
    return agg

FORECAST_FEATURES = [
    "revenue_lag_1", "revenue_lag_2", "revenue_lag_3",
    "paid_lag_1", "revenue_roll3", "revenue_roll6",
    "late_ratio", "collection_ratio", "overdue_amt",
    "invoice_count", "month_num", "is_q4",
]

def walk_forward_mape(model, df, n_test=6):
    """Walk-forward validation — chuẩn cho time series"""
    months = sorted(df["year_month"].unique())
    errors = []

    for i in range(n_test):
        test_month = months[-(n_test - i)]
        train_months = months[:-(n_test - i)]

        train = df[df["year_month"].isin(train_months)]
        test  = df[df["year_month"] == test_month]

        if len(train) < 10 or len(test) == 0:
            continue

        X_tr = train[FORECAST_FEATURES].fillna(0)
        y_tr = train["target_next_revenue"]
        X_te = test[FORECAST_FEATURES].fillna(0)
        y_te = test["target_next_revenue"]

        model.fit(X_tr, y_tr)
        y_pred = model.predict(X_te)
        mape = mean_absolute_percentage_error(y_te, y_pred)
        errors.append(mape)

    return np.mean(errors) if errors else 1.0

def main():
    df = pd.read_parquet(GOLD_PATH)
    forecast_df = build_forecast_dataset(df)
    print(f"Forecast dataset: {len(forecast_df)} months")
    print(f"Revenue range: {forecast_df['total_invoiced'].min():,.0f} → {forecast_df['total_invoiced'].max():,.0f}")

    # Train/test split
    months = sorted(forecast_df["year_month"].unique())
    train_months = months[:-6]
    test_months  = months[-6:]

    train = forecast_df[forecast_df["year_month"].isin(train_months)]
    test  = forecast_df[forecast_df["year_month"].isin(test_months)]

    X_train = train[FORECAST_FEATURES].fillna(0)
    y_train = train["target_next_revenue"]
    X_test  = test[FORECAST_FEATURES].fillna(0)
    y_test  = test["target_next_revenue"]

    mlflow.set_experiment("forecast_model")

    models = {
        "LinearRegression":    LinearRegression(),
        "GradientBoosting":    GradientBoostingRegressor(
            n_estimators=100, random_state=42),
    }

    best_mape  = 999
    best_model = None
    best_name  = ""

    print("\n=== MODEL COMPARISON ===")
    for name, model in models.items():
        with mlflow.start_run(run_name=f"FC_{name}"):
            wf_mape = walk_forward_mape(model, forecast_df)

            model.fit(X_train, y_train)
            y_pred     = model.predict(X_test)
            test_mape  = mean_absolute_percentage_error(y_test, y_pred)

            mlflow.log_param("model", name)
            mlflow.log_metric("walkforward_mape", wf_mape)
            mlflow.log_metric("test_mape", test_mape)
            mlflow.sklearn.log_model(model, name)

            target = "✅" if test_mape < 0.10 else "⚠️"
            print(f"{name:25s} | WF MAPE: {wf_mape:.1%} | "
                  f"Test MAPE: {test_mape:.1%} {target}")

            if test_mape < best_mape:
                best_mape  = test_mape
                best_name  = name
                best_model = model
                best_wf    = wf_mape

    print(f"\n✅ Best: {best_name} | MAPE: {best_mape:.1%}")

    # Dự báo tháng tới
    last_row   = forecast_df.iloc[-1:][FORECAST_FEATURES].fillna(0)
    next_rev   = best_model.predict(last_row)[0]
    print(f"\n📈 Dự báo doanh thu tháng tới: {next_rev:,.0f} VND")

    # Lưu
    model_path = MODEL_DIR / "forecast_model.pkl"
    with open(model_path, "wb") as f:
        pickle.dump(best_model, f)

    meta = {
        "model_name":       best_name,
        "test_mape":        round(best_mape, 4),
        "walkforward_mape": round(best_wf, 4),
        "features":         FORECAST_FEATURES,
        "target":           "target_next_revenue",
        "next_month_forecast": float(next_rev),
        "train_months":     len(train_months),
        "test_months":      len(test_months),
    }
    with open(MODEL_DIR / "forecast_meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    print(f"✅ Saved: {model_path}")
    print(f"✅ Meta:  models/forecast_meta.json")

if __name__ == "__main__":
    main()
"""
run_pipeline.py — chạy toàn bộ pipeline end-to-end
Usage: python run_pipeline.py [all|data|etl|train|serve|test]
"""
import sys
import os
import subprocess
import time
from pathlib import Path

os.environ["PYTHONPATH"] = str(Path(__file__).parent)

STEPS = {
    "data":     ("Sinh dữ liệu 360k dòng",         "src/data_generation/generate_data.py"),
    "bronze":   ("Bronze layer — ingest",            "src/bronze/ingest_invoices.py"),
    "silver":   ("Silver layer — monthly summary",   "src/silver/silver_from_invoices.py"),
    "gold":     ("Gold layer — feature engineering", "src/gold/gold_features_from_invoices.py"),
    "train":    ("Train Risk Model + MLflow",        "src/modeling/train_risk_model.py"),
    "warning":  ("Train Early Warning Model",        "src/modeling/train_early_warning_model.py"),
    "forecast": ("Train Forecast Model",             "src/modeling/train_forecast_model.py"),
    "shap":     ("SHAP explanation",                 "src/modeling/shap_analysis.py"),
    "narrative":("Narrative tiếng Việt",             "src/business_logic/narrative_generator.py"),
    "serve":    ("Build serving tables",             "src/marts/export_risk_dashboard_table.py"),
    "test":     ("Anti-leakage tests",               "tests/test_leakage.py"),
    "test_etl": ("ETL pipeline tests",               "tests/test_etl_pipeline.py"),
    "test_biz": ("Business logic tests",             "tests/test_business_logic.py"),
}

PIPELINES = {
    "all":   ["data", "bronze", "silver", "gold",
              "train", "warning", "forecast",
              "shap", "narrative", "serve",
              "test", "test_etl", "test_biz"],
    "etl":   ["bronze", "silver", "gold"],
    "ml":    ["train", "warning", "forecast", "shap"],
    "test":  ["test", "test_etl", "test_biz"],
}


def run_step(key: str) -> bool:
    label, script = STEPS[key]
    print(f"\n{'='*55}")
    print(f"▶ {label}")
    print(f"  Script: {script}")
    print(f"{'='*55}")

    t0 = time.time()
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).parent)}
    result = subprocess.run(
        [sys.executable, script],
        env=env,
        capture_output=False,
    )
    elapsed = round(time.time() - t0, 1)

    if result.returncode == 0:
        print(f"✅ {label} — {elapsed}s")
        return True
    else:
        print(f"❌ FAILED: {label} (exit code {result.returncode})")
        return False


def main():
    arg = sys.argv[1] if len(sys.argv) > 1 else "all"

    # Resolve pipeline
    if arg in PIPELINES:
        steps = PIPELINES[arg]
    elif arg in STEPS:
        steps = [arg]
    else:
        print(f"Usage: python run_pipeline.py [{'/'.join(list(PIPELINES)+list(STEPS))}]")
        sys.exit(1)

    print(f"\n🚀 FIAM Pipeline: {arg.upper()}")
    print(f"   Steps: {' → '.join(steps)}")

    t_start = time.time()
    passed = 0

    for step in steps:
        ok = run_step(step)
        if ok:
            passed += 1
        else:
            print(f"\n⛔ Pipeline dừng tại bước: {step}")
            break

    total = round(time.time() - t_start, 1)
    print(f"\n{'='*55}")
    print(f"KẾT QUẢ: {passed}/{len(steps)} bước thành công")
    print(f"Thời gian: {total}s")
    if passed == len(steps):
        print("✅ PIPELINE HOÀN THÀNH!")
    print(f"{'='*55}")


if __name__ == "__main__":
    main()
# Calibration Report — Early Warning 30d
Generated: 2026-05-21 18:02

## Summary

| Metric | Before (raw) | After (temperature) |
|--------|-------------|----------------|
| Mean calibration error | 0.3550 | 0.0676 |
| Is well calibrated (MCE < 0.05) | NO | NO |
| Best Brier score | 0.3351 | 0.2497 |

## Method Comparison

| Method | MCE | Brier | PR AUC | Recall@Top20% |
|--------|-----|-------|--------|---------------|
| raw                    |  0.355 |  0.3351 |   0.486 |       0.1765 |
| isotonic               | 0.3276 |  0.2727 |  0.4722 |       0.1765 |
| platt                  |  0.098 |  0.2555 |  0.4509 |       0.1765 |
| platt_weighted         | 0.0325 |  0.2511 |  0.4509 |       0.1765 |
| temperature (T=20.0)   | 0.0676 |  0.2497 |   0.486 |       0.1765 | ← **SELECTED**
| beta                   | 0.1708 |  0.2825 |  0.4223 |       0.1765 |
| bin_smoothed           | 0.3953 |  0.2733 |  0.4565 |       0.1765 |

## Reliability Table — BEFORE (raw XGBoost)

| Predicted Band | Count | Actual Overdue Rate |
|----------------|-------|---------------------|
| 0-20%          |    14 |               42.9% |
| 20-40%         |     9 |               44.4% |
| 40-60%         |     5 |               80.0% |
| 60-80%         |     3 |               33.3% |
| 80-100%        |     5 |               40.0% |

## Reliability Table — AFTER (temperature)

| Predicted Band | Count | Actual Overdue Rate |
|----------------|-------|---------------------|
| 0-20%          |     0 |                   — |
| 20-40%         |     0 |                   — |
| 40-60%         |    36 |               47.2% |
| 60-80%         |     0 |                   — |
| 80-100%        |     0 |                   — |

## Reliability Curve (10-bin, best method)

Mean predicted values:
0.4817, 0.5169

Fraction of positives:
0.5, 0.4

## Copilot Wording Policy

⚠ Model is **NOT well calibrated** (MCE = 0.0676 ≥ 0.05). Copilot MUST use **"xác suất ước tính"** or **"mức cảnh báo nội bộ"** — NOT exact-probability claims.

### Calibration interpretation
A well-calibrated model satisfies: predicted probability ≈ actual overdue frequency.
Example: customers in the 40-60% predicted band should go overdue ~50% of the time.

Threshold used: MCE < 0.05

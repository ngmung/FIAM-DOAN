# Calibration Report — Early Warning 30d
Generated: 2026-05-21 00:14

## Summary

| Metric | Value |
|--------|-------|
| Best calibration method | platt |
| Brier score (raw XGBoost) | 0.0217 |
| Brier score (isotonic) | 0.0179 |
| Brier score (Platt) | 0.0177 |
| Best Brier score | 0.0177 |
| Mean calibration error | 0.0783 |
| Is well calibrated (MCE < 0.05) | NO |

## Reliability Table

| Predicted Band | Count | Actual Overdue Rate |
|----------------|-------|---------------------|
| 0-20%          |  2271 |                0.0% |
| 20-40%         |     4 |               50.0% |
| 40-60%         |    11 |               63.6% |
| 60-80%         |   214 |               75.2% |
| 80-100%        |     0 |                   — |

## Reliability Curve (10-bin)

Mean predicted values:
0.0035, 0.3682, 0.4654, 0.5557, 0.6724, 0.7506

Fraction of positives:
0.0004, 0.5, 0.75, 0.5714, 0.7, 0.7577

## Copilot Wording Policy

⚠ Probabilities are NOT well calibrated — Copilot MUST use **"mức cảnh báo nội bộ"** (NOT "xác suất").

A well-calibrated model satisfies: predicted probability ≈ actual frequency.
Threshold: mean calibration error < 0.05 (current = 0.0783).

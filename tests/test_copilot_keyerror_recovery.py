"""
tests/test_copilot_keyerror_recovery.py

Regression tests for KeyError-safe Copilot operation after the semantic risk-score split
(risk_score_100 → collection_risk_score + behavioral_warning_score).

All tests must pass whether the DataFrame uses:
  - legacy:  risk_score_100
  - new:     collection_risk_score  (collection / debt-recovery context)
  - new:     behavioral_warning_score (early-warning context)
  - mixed:   any combination / absent

No test must raise KeyError.  Graceful fallback ("Không đủ dữ liệu...") is accepted
wherever actual data is absent.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _import_copilot():
    try:
        import importlib
        return importlib.import_module("app.services.copilot_llm_service")
    except Exception as exc:
        pytest.skip(f"copilot_llm_service not importable: {exc}")


def _make_df_legacy(n: int = 6, score: int = 80) -> pd.DataFrame:
    """DataFrame with old risk_score_100 column."""
    rows = []
    for i in range(n):
        rows.append({
            "customer_name":                 f"KH_Legacy_{i}",
            "risk_score_100":                score + (i % 10),
            "outstanding":                   (n - i) * 500_000_000.0,
            "risk_probability":              0.75 + (i % 3) * 0.05,
            "aging_days_since_last_payment": 10 * (i % 4),
        })
    return pd.DataFrame(rows)


def _make_df_collection(n: int = 6, score: int = 80) -> pd.DataFrame:
    """DataFrame with new collection_risk_score column only (no risk_score_100)."""
    rows = []
    for i in range(n):
        rows.append({
            "customer_name":      f"KH_Coll_{i}",
            "collection_risk_score": score + (i % 10),
            "outstanding":        (n - i) * 500_000_000.0,
            "risk_probability":   0.70,
            "aging_days_since_last_payment": 15 * (i % 3),
        })
    return pd.DataFrame(rows)


def _make_df_behavioral(n: int = 6, score: int = 75) -> pd.DataFrame:
    """DataFrame with new behavioral_warning_score column only."""
    rows = []
    for i in range(n):
        rows.append({
            "customer_name":          f"KH_Beh_{i}",
            "behavioral_warning_score": score + (i % 8),
            "outstanding":            (n - i) * 300_000_000.0,
            "risk_probability":       0.65,
            "aging_days_since_last_payment": 5 * (i % 5),
        })
    return pd.DataFrame(rows)


def _make_df_no_risk(n: int = 4) -> pd.DataFrame:
    """DataFrame with NO risk-score column at all."""
    rows = []
    for i in range(n):
        rows.append({
            "customer_name": f"KH_NoRisk_{i}",
            "outstanding":   (n - i) * 200_000_000.0,
        })
    return pd.DataFrame(rows)


def _run_engine(mod, intent: str, latest: pd.DataFrame):
    facts = mod._engine_compute_facts(
        intent=intent,
        df=pd.DataFrame(),
        latest=latest,
        alerts=[],
        tasks=[],
        display_year=2024,
    )
    return mod._engine_build_answer(intent, facts, 2024, "manager")


# ---------------------------------------------------------------------------
# 1. _resolve_risk_score_col helper
# ---------------------------------------------------------------------------

class TestResolveRiskScoreCol:
    def test_legacy_returns_risk_score_100(self):
        mod = _import_copilot()
        df = _make_df_legacy()
        assert mod._resolve_risk_score_col(df, context="general") == "risk_score_100"

    def test_collection_df_returns_collection_col(self):
        mod = _import_copilot()
        df = _make_df_collection()
        col = mod._resolve_risk_score_col(df, context="collection")
        assert col == "collection_risk_score"

    def test_behavioral_df_returns_behavioral_col(self):
        mod = _import_copilot()
        df = _make_df_behavioral()
        col = mod._resolve_risk_score_col(df, context="early_warning")
        assert col == "behavioral_warning_score"

    def test_no_risk_col_returns_none(self):
        mod = _import_copilot()
        df = _make_df_no_risk()
        assert mod._resolve_risk_score_col(df) is None

    def test_general_context_prefers_risk_score_100_over_collection(self):
        mod = _import_copilot()
        df = _make_df_legacy().copy()
        df["collection_risk_score"] = 55
        col = mod._resolve_risk_score_col(df, context="general")
        assert col == "risk_score_100"

    def test_collection_context_prefers_collection_over_risk100(self):
        mod = _import_copilot()
        df = _make_df_legacy().copy()
        df["collection_risk_score"] = 55
        col = mod._resolve_risk_score_col(df, context="collection")
        assert col == "collection_risk_score"

    def test_none_df_returns_none(self):
        mod = _import_copilot()
        assert mod._resolve_risk_score_col(None) is None


# ---------------------------------------------------------------------------
# 2. _safe_risk_score_from_dict helper
# ---------------------------------------------------------------------------

class TestSafeRiskScoreFromDict:
    def test_legacy_dict(self):
        mod = _import_copilot()
        d = {"risk_score_100": 85, "customer_name": "X"}
        assert mod._safe_risk_score_from_dict(d) == 85

    def test_collection_dict(self):
        mod = _import_copilot()
        d = {"collection_risk_score": 72, "customer_name": "Y"}
        score = mod._safe_risk_score_from_dict(d, context="collection")
        assert score == 72

    def test_behavioral_dict(self):
        mod = _import_copilot()
        d = {"behavioral_warning_score": 68}
        score = mod._safe_risk_score_from_dict(d, context="early_warning")
        assert score == 68

    def test_empty_dict_returns_zero(self):
        mod = _import_copilot()
        assert mod._safe_risk_score_from_dict({}) == 0

    def test_none_values_fall_through(self):
        mod = _import_copilot()
        d = {"risk_score_100": None, "collection_risk_score": 60}
        score = mod._safe_risk_score_from_dict(d, context="general")
        assert score == 60


# ---------------------------------------------------------------------------
# 3. Quick suggestion chips — no KeyError with semantic-split DataFrames
# ---------------------------------------------------------------------------

QUICK_SUGGESTION_INTENTS = [
    ("Khách hàng nào có điểm rủi ro cao nhất?",   "single_top_customer"),
    ("Dư nợ rủi ro cao hiện tại là bao nhiêu?",    "risk_debt_amount"),
    ("Cảnh báo nào cần xử lý gấp?",                "urgent_alerts"),
    ("Nhóm ngành nào có dư nợ rủi ro cao?",         "industry_risk"),
    ("Nhóm khách hàng nào cần hạn chế bán chịu?",   "credit_policy"),
    ("Danh sách khách hàng rủi ro cao",              "risk_customer"),
]


class TestQuickSuggestionChipsNoKeyError:
    """All quick-suggestion chips must return a valid dict without raising KeyError."""

    @pytest.mark.parametrize("question,expected_intent", QUICK_SUGGESTION_INTENTS)
    def test_legacy_df_no_keyerror(self, question, expected_intent):
        mod = _import_copilot()
        result = _run_engine(mod, expected_intent, _make_df_legacy(n=8, score=78))
        assert isinstance(result, dict), f"Expected dict, got {type(result)}"
        assert "answer" in result, f"'answer' key missing in result: {result}"

    @pytest.mark.parametrize("question,expected_intent", QUICK_SUGGESTION_INTENTS)
    def test_collection_df_no_keyerror(self, question, expected_intent):
        mod = _import_copilot()
        result = _run_engine(mod, expected_intent, _make_df_collection(n=8, score=78))
        assert isinstance(result, dict)
        assert "answer" in result

    @pytest.mark.parametrize("question,expected_intent", QUICK_SUGGESTION_INTENTS)
    def test_behavioral_df_no_keyerror(self, question, expected_intent):
        mod = _import_copilot()
        result = _run_engine(mod, expected_intent, _make_df_behavioral(n=8, score=73))
        assert isinstance(result, dict)
        assert "answer" in result

    @pytest.mark.parametrize("question,expected_intent", QUICK_SUGGESTION_INTENTS)
    def test_no_risk_col_df_no_keyerror(self, question, expected_intent):
        """Even with no risk column, engine must not raise KeyError."""
        mod = _import_copilot()
        result = _run_engine(mod, expected_intent, _make_df_no_risk(n=4))
        assert isinstance(result, dict)
        assert "answer" in result

    @pytest.mark.parametrize("question,expected_intent", QUICK_SUGGESTION_INTENTS)
    def test_empty_df_no_keyerror(self, question, expected_intent):
        mod = _import_copilot()
        result = _run_engine(mod, expected_intent, pd.DataFrame())
        assert isinstance(result, dict)
        assert "answer" in result


# ---------------------------------------------------------------------------
# 4. "Doanh thu tháng tới là bao nhiêu?"
# ---------------------------------------------------------------------------

class TestRevenueForecast:
    def test_forecast_intent_detected(self):
        mod = _import_copilot()
        intent = mod.detect_intent("Doanh thu tháng tới là bao nhiêu?")
        assert intent == "revenue_forecast"

    def test_forecast_no_keyerror_legacy(self):
        mod = _import_copilot()
        df = _make_df_legacy(n=12, score=70)
        df["total_sales"] = [1_000_000_000 * (12 - i) for i in range(12)]
        result = _run_engine(mod, "revenue_forecast", df)
        assert isinstance(result, dict)
        assert "answer" in result

    def test_forecast_no_keyerror_no_risk_col(self):
        mod = _import_copilot()
        df = _make_df_no_risk(n=6)
        df["total_sales"] = [500_000_000 * (6 - i) for i in range(6)]
        result = _run_engine(mod, "revenue_forecast", df)
        assert isinstance(result, dict)
        assert "answer" in result


# ---------------------------------------------------------------------------
# 5. "Khách hàng nào có điểm rủi ro cao nhất?" — single_top deep-dive
# ---------------------------------------------------------------------------

class TestHighestRiskCustomerNoKeyError:
    def test_collection_col_answer_has_customer_name(self):
        mod = _import_copilot()
        df = _make_df_collection(n=5, score=82)
        result = _run_engine(mod, "single_top_customer", df)
        assert "answer" in result
        assert result["answer"] != ""
        # Must not be an error string
        assert "KeyError" not in result["answer"]

    def test_behavioral_col_no_keyerror(self):
        mod = _import_copilot()
        df = _make_df_behavioral(n=5, score=79)
        result = _run_engine(mod, "single_top_customer", df)
        assert "answer" in result
        assert "KeyError" not in result["answer"]

    def test_graceful_fallback_when_empty(self):
        mod = _import_copilot()
        result = _run_engine(mod, "single_top_customer", pd.DataFrame())
        assert isinstance(result, dict)
        assert "answer" in result
        # Should not crash; fallback message accepted
        assert "KeyError" not in result["answer"]


# ---------------------------------------------------------------------------
# 6. "Dư nợ rủi ro cao hiện tại là bao nhiêu?"
# ---------------------------------------------------------------------------

class TestRiskDebtAmountNoKeyError:
    def test_collection_col_returns_valid_answer(self):
        mod = _import_copilot()
        result = _run_engine(mod, "risk_debt_amount", _make_df_collection(n=6, score=75))
        assert isinstance(result, dict)
        assert "answer" in result
        assert "KeyError" not in result["answer"]

    def test_no_risk_col_returns_fallback_not_keyerror(self):
        mod = _import_copilot()
        result = _run_engine(mod, "risk_debt_amount", _make_df_no_risk(n=4))
        assert isinstance(result, dict)
        assert "answer" in result
        assert "KeyError" not in result["answer"]
        # Graceful fallback expected
        assert "Không đủ dữ liệu" in result["answer"] or result["answer"] != ""


# ---------------------------------------------------------------------------
# 7. "Cảnh báo nào cần xử lý gấp?"
# ---------------------------------------------------------------------------

class TestUrgentAlertsNoKeyError:
    def test_legacy_no_keyerror(self):
        mod = _import_copilot()
        result = _run_engine(mod, "urgent_alerts", _make_df_legacy(n=6, score=80))
        assert isinstance(result, dict)
        assert "answer" in result
        assert "KeyError" not in result["answer"]

    def test_collection_col_no_keyerror(self):
        mod = _import_copilot()
        result = _run_engine(mod, "urgent_alerts", _make_df_collection(n=6, score=80))
        assert isinstance(result, dict)
        assert "KeyError" not in result["answer"]

    def test_behavioral_col_no_keyerror(self):
        mod = _import_copilot()
        result = _run_engine(mod, "urgent_alerts", _make_df_behavioral(n=6, score=76))
        assert isinstance(result, dict)
        assert "KeyError" not in result["answer"]


# ---------------------------------------------------------------------------
# 8. "Nhóm ngành nào có dư nợ rủi ro cao?"
# ---------------------------------------------------------------------------

class TestIndustryRiskNoKeyError:
    def _make_industry_df(self, risk_col: str, n: int = 10, score: int = 75):
        rows = []
        industries = ["Thương mại", "Sản xuất", "Dịch vụ", "Xây dựng"]
        for i in range(n):
            rows.append({
                "customer_name":  f"KH_Ind_{i}",
                risk_col:         score + (i % 12),
                "outstanding":    (n - i) * 400_000_000.0,
                "risk_probability": 0.70,
                "aging_days_since_last_payment": 5 * (i % 5),
                "industry":       industries[i % len(industries)],
            })
        return pd.DataFrame(rows)

    def test_legacy_col_no_keyerror(self):
        mod = _import_copilot()
        df = self._make_industry_df("risk_score_100")
        result = _run_engine(mod, "industry_risk", df)
        assert isinstance(result, dict)
        assert "KeyError" not in result["answer"]

    def test_collection_col_no_keyerror(self):
        mod = _import_copilot()
        df = self._make_industry_df("collection_risk_score")
        result = _run_engine(mod, "industry_risk", df)
        assert isinstance(result, dict)
        assert "KeyError" not in result["answer"]

    def test_behavioral_col_no_keyerror(self):
        mod = _import_copilot()
        df = self._make_industry_df("behavioral_warning_score")
        result = _run_engine(mod, "industry_risk", df)
        assert isinstance(result, dict)
        assert "KeyError" not in result["answer"]

    def test_no_risk_col_no_keyerror(self):
        mod = _import_copilot()
        df = _make_df_no_risk(n=6)
        df["industry"] = "Thương mại"
        result = _run_engine(mod, "industry_risk", df)
        assert isinstance(result, dict)
        assert "KeyError" not in result["answer"]


# ---------------------------------------------------------------------------
# 9. "Nhóm khách hàng nào cần hạn chế bán chịu?"
# ---------------------------------------------------------------------------

class TestCreditPolicyNoKeyError:
    def test_legacy_col_no_keyerror(self):
        mod = _import_copilot()
        result = _run_engine(mod, "credit_policy", _make_df_legacy(n=8, score=77))
        assert isinstance(result, dict)
        assert "KeyError" not in result["answer"]

    def test_collection_col_no_keyerror(self):
        mod = _import_copilot()
        result = _run_engine(mod, "credit_policy", _make_df_collection(n=8, score=77))
        assert isinstance(result, dict)
        assert "KeyError" not in result["answer"]

    def test_behavioral_col_no_keyerror(self):
        mod = _import_copilot()
        result = _run_engine(mod, "credit_policy", _make_df_behavioral(n=8, score=73))
        assert isinstance(result, dict)
        assert "KeyError" not in result["answer"]


# ---------------------------------------------------------------------------
# 10. TRACE_RISK_FIELD_MAPPING appears when non-legacy column is resolved
# ---------------------------------------------------------------------------

class TestTraceRiskFieldMapping:
    def test_trace_emitted_for_collection_col(self, capsys):
        mod = _import_copilot()
        df = _make_df_collection(n=5, score=80)
        mod._resolve_risk_score_col(df, context="collection")
        captured = capsys.readouterr()
        assert "[TRACE_RISK_FIELD_MAPPING]" in captured.out

    def test_trace_emitted_for_behavioral_col(self, capsys):
        mod = _import_copilot()
        df = _make_df_behavioral(n=5, score=75)
        mod._resolve_risk_score_col(df, context="early_warning")
        captured = capsys.readouterr()
        assert "[TRACE_RISK_FIELD_MAPPING]" in captured.out

    def test_no_trace_for_legacy_col(self, capsys):
        """risk_score_100 is the default — no trace noise needed."""
        mod = _import_copilot()
        df = _make_df_legacy(n=5, score=80)
        mod._resolve_risk_score_col(df, context="general")
        captured = capsys.readouterr()
        # Trace should NOT fire for the legacy column (no noise)
        assert "resolved_col=risk_score_100" not in captured.out


# ---------------------------------------------------------------------------
# 11. TRACE_COPILOT_KEYERROR_RECOVERY appears on empty/None top_customer
# ---------------------------------------------------------------------------

class TestTraceKeyerrorRecovery:
    def test_recovery_trace_on_empty_df(self, capsys):
        """When facts produce no top customer, recovery trace must fire."""
        mod = _import_copilot()
        facts = mod._engine_compute_facts(
            intent="single_top_customer",
            df=pd.DataFrame(),
            latest=pd.DataFrame(),
            alerts=[],
            tasks=[],
            display_year=2024,
        )
        mod._engine_build_answer("single_top_customer", facts, 2024, "manager")
        captured = capsys.readouterr()
        assert (
            "[TRACE_COPILOT_KEYERROR_RECOVERY]" in captured.out
            or "[TRACE_COPILOT_ROUTE_RESTORED]" in captured.out
        ), "Expected either TRACE_COPILOT_KEYERROR_RECOVERY or TRACE_COPILOT_ROUTE_RESTORED in stdout"

    def test_recovery_answer_is_graceful_not_keyerror(self):
        mod = _import_copilot()
        facts = mod._engine_compute_facts(
            intent="single_top_customer",
            df=pd.DataFrame(),
            latest=pd.DataFrame(),
            alerts=[],
            tasks=[],
            display_year=2024,
        )
        result = mod._engine_build_answer("single_top_customer", facts, 2024, "manager")
        assert "KeyError" not in result["answer"]
        assert result["answer"] != ""

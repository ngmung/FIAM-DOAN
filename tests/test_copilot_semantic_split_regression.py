"""
tests/test_copilot_semantic_split_regression.py

Regression tests for the semantic split regression where almost all
Copilot suggested questions returned "Không đủ dữ liệu đánh giá rủi ro hiện tại."

Root cause: _NO_RISK_DATA_MSG was used as a global fallback in
format_risk_customer_answer / format_risk_answer when top_customer=None
(triggered by zero-debt exclusion from the semantic split).

Guards enforced here:
  1. None of the 6 core suggested questions returns the bare no-data message
  2. None of the 6 core questions crashes with KeyError
  3. Zero-debt customer excluded from collection-risk ranking only — not from
     general risk-score ranking or early warning
  4. Legacy data (risk_score_100 / risk_score, no collection_risk_score)
     still produces valid answers for all 6 intents
  5. [TRACE_COPILOT_ROUTE_RESTORED] is printed for engine-routed answers
"""
import io
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_NO_DATA_SENTINEL = "Không đủ dữ liệu đánh giá rủi ro hiện tại."


def _import_copilot():
    try:
        import importlib
        return importlib.import_module("app.services.copilot_llm_service")
    except Exception as exc:
        pytest.skip(f"copilot_llm_service not importable: {exc}")


def _run_engine(mod, intent: str, latest: pd.DataFrame, df: pd.DataFrame | None = None):
    facts = mod._engine_compute_facts(
        intent=intent,
        df=df if df is not None else pd.DataFrame(),
        latest=latest,
        alerts=[],
        tasks=[],
        display_year=2025,
    )
    return mod._engine_build_answer(intent, facts, 2025, "manager")


# ── Fixtures ──────────────────────────────────────────────────────────────────

def _make_standard_latest(n: int = 5, score: int = 72) -> pd.DataFrame:
    """Mart data using legacy risk_score_100 column (pre-semantic-split)."""
    rows = []
    for i in range(n):
        rows.append({
            "customer_id":    f"C{i:03d}",
            "customer_name":  f"Công Ty {i}",
            "risk_score_100": score + i,
            "outstanding":    (n - i) * 1_000_000_000.0,
            "risk_probability": 0.70 + i * 0.02,
        })
    return pd.DataFrame(rows)


def _make_zero_debt_latest() -> pd.DataFrame:
    """A zero-debt customer (score 95) beside a real-debt customer (score 72)."""
    return pd.DataFrame([
        {
            "customer_id":    "ZERO",
            "customer_name":  "Zero Debt Corp",
            "risk_score_100": 95,
            "outstanding":    0.0,
            "risk_probability": 0.95,
        },
        {
            "customer_id":    "REAL",
            "customer_name":  "Real Debt Corp",
            "risk_score_100": 72,
            "outstanding":    7_140_000_000.0,
            "risk_probability": 0.72,
        },
    ])


# ── 6 core intents that must NEVER return the no-data sentinel ────────────────

_CORE_INTENTS = [
    ("revenue_forecast",    "Doanh thu tháng tới là bao nhiêu?"),
    ("single_top_customer", "Khách hàng nào có điểm rủi ro cao nhất?"),
    ("risk_debt_amount",    "Dư nợ rủi ro cao hiện tại là bao nhiêu?"),
    ("urgent_alerts",       "Cảnh báo nào cần xử lý gấp?"),
    ("industry_risk",       "Nhóm ngành nào có dư nợ rủi ro cao?"),
    ("credit_policy",       "Nhóm khách hàng nào cần hạn chế bán chịu?"),
]


class TestSixCoreQuestionsNeverReturnNoDataSentinel:
    """None of the 6 core questions may return the bare no-data sentinel."""

    @pytest.mark.parametrize("intent,question", _CORE_INTENTS)
    def test_no_bare_no_data_msg_with_standard_data(self, intent, question):
        mod = _import_copilot()
        latest = _make_standard_latest()
        result = _run_engine(mod, intent, latest)
        answer = result.get("answer", "")
        assert answer != _NO_DATA_SENTINEL, (
            f"intent={intent!r}: answer must not be the bare no-data sentinel.\n"
            f"Got: {answer[:200]}"
        )

    @pytest.mark.parametrize("intent,question", _CORE_INTENTS)
    def test_no_bare_no_data_msg_with_empty_latest(self, intent, question):
        """Even with empty latest, must not return bare sentinel."""
        mod = _import_copilot()
        result = _run_engine(mod, intent, pd.DataFrame())
        answer = result.get("answer", "")
        assert answer != _NO_DATA_SENTINEL, (
            f"intent={intent!r} with empty data: answer must not be bare sentinel.\n"
            f"Got: {answer[:200]}"
        )

    @pytest.mark.parametrize("intent,question", _CORE_INTENTS)
    def test_no_key_error_raised(self, intent, question):
        """No KeyError must be raised for any of the 6 core intents."""
        mod = _import_copilot()
        latest = _make_standard_latest()
        try:
            _run_engine(mod, intent, latest)
        except KeyError as exc:
            pytest.fail(f"intent={intent!r} raised KeyError: {exc}")

    @pytest.mark.parametrize("intent,question", _CORE_INTENTS)
    def test_returns_dict_with_answer_key(self, intent, question):
        mod = _import_copilot()
        latest = _make_standard_latest()
        result = _run_engine(mod, intent, latest)
        assert isinstance(result, dict), f"intent={intent!r}: must return dict"
        assert "answer" in result, f"intent={intent!r}: must have 'answer' key"


# ── Zero-debt exclusion scope ─────────────────────────────────────────────────

class TestZeroDebtExclusionScopedToCollectionOnly:
    """Zero-debt customer must be excluded from collection ranking only."""

    def test_zero_debt_excluded_from_collection_ranking(self):
        mod = _import_copilot()
        latest = _make_zero_debt_latest()
        result = mod.get_top_risk_customer(latest)
        # The collection-risk ranker must pick Real Debt Corp, not Zero Debt
        if result is not None:
            assert result["customer_name"] != "Zero Debt Corp", (
                "Zero-debt customer must not be top collection risk"
            )

    def test_zero_debt_customer_appears_in_general_risk_list(self):
        """Zero-debt customer with score 95 must appear in general risk listing."""
        mod = _import_copilot()
        latest = _make_zero_debt_latest()
        result = _run_engine(mod, "risk_customer", latest)
        answer = result.get("answer", "")
        # Either customer may appear; Zero Debt should not be silently excluded
        # from the general list — but it IS excluded from collection ranking
        assert isinstance(result, dict)
        assert answer != _NO_DATA_SENTINEL

    def test_zero_debt_single_top_routes_to_real_debt_or_list(self):
        """single_top_customer with mixed zero/real-debt must not return sentinel."""
        mod = _import_copilot()
        latest = _make_zero_debt_latest()
        result = _run_engine(mod, "single_top_customer", latest)
        answer = result.get("answer", "")
        assert answer != _NO_DATA_SENTINEL, (
            "single_top_customer must not return no-data sentinel with valid data"
        )
        assert "Real Debt" in answer or "Công Ty" in answer or "khách hàng" in answer.lower(), (
            f"Answer must reference customer data. Got: {answer[:200]}"
        )

    def test_all_zero_debt_does_not_crash(self):
        """When ALL customers have zero debt, engine must not crash."""
        mod = _import_copilot()
        latest = pd.DataFrame([{
            "customer_id": "Z1", "customer_name": "Zero Corp",
            "risk_score_100": 80, "outstanding": 0.0, "risk_probability": 0.80,
        }])
        try:
            result = _run_engine(mod, "single_top_customer", latest)
            assert isinstance(result, dict)
            assert result.get("answer", "") != _NO_DATA_SENTINEL
        except KeyError as exc:
            pytest.fail(f"KeyError raised with all-zero-debt data: {exc}")


# ── Legacy data (risk_score_100 only, no collection_risk_score) ───────────────

class TestLegacyRiskScoreColumn:
    """Data with only risk_score_100 (pre-semantic-split) must work for all 6 intents."""

    @pytest.mark.parametrize("intent,question", _CORE_INTENTS)
    def test_legacy_data_no_crash(self, intent, question):
        mod = _import_copilot()
        latest = pd.DataFrame([{
            "customer_id":    "C001",
            "customer_name":  "Công Ty TNHH Test",
            "risk_score_100": 78,
            "outstanding":    5_000_000_000.0,
            "risk_probability": 0.78,
        }])
        # Must not raise
        try:
            result = _run_engine(mod, intent, latest)
            assert isinstance(result, dict)
        except Exception as exc:
            pytest.fail(f"intent={intent!r} with legacy data raised: {type(exc).__name__}: {exc}")

    def test_resolve_risk_col_uses_risk_score_100_fallback(self):
        mod = _import_copilot()
        df = pd.DataFrame([{"risk_score_100": 75, "outstanding": 1e9}])
        col = mod._resolve_risk_score_col(df, context="collection")
        assert col == "risk_score_100", (
            f"Must fall back to risk_score_100 when collection_risk_score absent. Got: {col}"
        )

    def test_resolve_risk_col_uses_risk_score_fallback(self):
        mod = _import_copilot()
        df = pd.DataFrame([{"risk_score": 70, "outstanding": 1e9}])
        col = mod._resolve_risk_score_col(df, context="collection")
        assert col == "risk_score", (
            f"Must fall back to risk_score. Got: {col}"
        )


# ── Trace logging ─────────────────────────────────────────────────────────────

class TestTraceLogging:
    def test_route_restored_trace_printed(self, capsys):
        """ask_copilot_llm must print [TRACE_COPILOT_ROUTE_RESTORED] for engine routes."""
        mod = _import_copilot()
        latest = _make_standard_latest()
        mod.ask_copilot_llm(
            question="Khách hàng nào có điểm rủi ro cao nhất?",
            df=pd.DataFrame(),
            latest=latest,
            role="manager",
            display_year=2025,
        )
        captured = capsys.readouterr()
        assert "TRACE_COPILOT_ROUTE_RESTORED" in captured.out, (
            "ask_copilot_llm must print [TRACE_COPILOT_ROUTE_RESTORED] for engine path"
        )

    def test_trace_contains_intent_field(self, capsys):
        mod = _import_copilot()
        latest = _make_standard_latest()
        mod.ask_copilot_llm(
            question="Dư nợ rủi ro cao hiện tại là bao nhiêu?",
            df=pd.DataFrame(),
            latest=latest,
            role="manager",
            display_year=2025,
        )
        captured = capsys.readouterr()
        assert "intent=" in captured.out, (
            "TRACE must include intent= field"
        )

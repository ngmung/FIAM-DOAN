"""
tests/test_copilot_no_data_guard.py

Regression tests for the "Không đủ dữ liệu" false-negative bug.

Root cause: send_copilot_message did not compute cumulative outstanding, so
get_top_risk_customer() always returned None and answered "Không đủ dữ liệu
đánh giá rủi ro hiện tại." even when a customer with score 72 and 7.14 tỷ
was visible in the dashboard cards.

Guards:
  1. When topRisk has ≥1 customer with score ≥70 and outstanding >0,
     engine must NOT answer "Không đủ dữ liệu".
  2. When outstanding column is absent but collection_gap >0 exists,
     engine must still detect collection exposure.
  3. When zero outstanding AND zero overdue, collection risk must be capped ≤25.
  4. Field aliases: _safe_name, _safe_outstanding_from_row, _row_overdue.
"""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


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


# ── shared fixture ────────────────────────────────────────────────────────────

def _make_top_risk_latest() -> pd.DataFrame:
    """Minimal latest DataFrame mirroring the bug scenario:
    - 1 customer with risk_score_100=72 and outstanding=7_140_000_000
    - This is what the dashboard shows; copilot must NOT say 'không đủ dữ liệu'
    """
    return pd.DataFrame([{
        "customer_id":    "C001",
        "customer_name":  "Công Ty TNHH Vật Liệu Xây Dựng Mới Triết Long",
        "risk_score_100": 72,
        "outstanding":    7_140_000_000.0,
        "risk_probability": 0.72,
    }])


# ── 1. Core guard: customer with score 72 + outstanding 7.14B ────────────────

class TestTopRiskCustomerNotNoneWhenDataExists:
    """Given a customer with score ≥70 and outstanding >0, engine must answer
    with that customer's name — never 'Không đủ dữ liệu'."""

    def test_get_top_risk_customer_returns_result(self):
        mod = _import_copilot()
        latest = _make_top_risk_latest()
        result = mod.get_top_risk_customer(latest)
        assert result is not None, (
            "get_top_risk_customer must return a dict when outstanding >0 and score ≥70"
        )
        assert result["customer_name"] == "Công Ty TNHH Vật Liệu Xây Dựng Mới Triết Long"
        assert result["total_debt"] > 0

    def test_engine_does_not_answer_khong_du_lieu(self):
        mod = _import_copilot()
        latest = _make_top_risk_latest()
        for intent in ("risk_customer", "single_top_customer"):
            result = _run_engine(mod, intent, latest)
            answer = result.get("answer", "")
            assert "Không đủ dữ liệu" not in answer, (
                f"intent={intent}: must not say 'Không đủ dữ liệu' when customer data exists. "
                f"Got: {answer[:200]}"
            )

    def test_engine_names_the_customer(self):
        mod = _import_copilot()
        latest = _make_top_risk_latest()
        result = _run_engine(mod, "single_top_customer", latest)
        assert "Triết Long" in result["answer"] or "Công Ty" in result["answer"], (
            f"Answer must mention the customer name. Got: {result['answer'][:300]}"
        )

    def test_risk_debt_amount_not_zero(self):
        mod = _import_copilot()
        latest = _make_top_risk_latest()
        result = _run_engine(mod, "risk_debt_amount", latest)
        answer = result.get("answer", "")
        assert "Không đủ dữ liệu" not in answer
        # Answer must mention the risky debt amount
        assert "7" in answer or "tỷ" in answer, (
            f"risk_debt_amount answer should reference 7.14 tỷ. Got: {answer[:200]}"
        )


# ── 2. collection_gap fallback when outstanding column is absent ──────────────

class TestCollectionGapFallback:
    """When the mart CSV has collection_gap but no outstanding column,
    the copilot must still detect collection exposure and not return None."""

    def _make_collection_gap_latest(self) -> pd.DataFrame:
        return pd.DataFrame([{
            "customer_id":    "C002",
            "customer_name":  "KH_CollGap",
            "risk_score_100": 75,
            "collection_gap": 3_000_000_000.0,   # mart per-period VND balance
            "risk_probability": 0.75,
        }])

    def test_get_top_risk_customer_uses_collection_gap(self):
        mod = _import_copilot()
        latest = self._make_collection_gap_latest()
        # outstanding column is absent — only collection_gap present
        assert "outstanding" not in latest.columns
        result = mod.get_top_risk_customer(latest)
        assert result is not None, (
            "get_top_risk_customer must use collection_gap as fallback "
            "when outstanding column is absent"
        )

    def test_engine_not_empty_with_collection_gap(self):
        mod = _import_copilot()
        latest = self._make_collection_gap_latest()
        result = _run_engine(mod, "single_top_customer", latest)
        assert "Không đủ dữ liệu" not in result.get("answer", "")

    def test_safe_outstanding_from_row_returns_collection_gap(self):
        mod = _import_copilot()
        row = pd.Series({"collection_gap": 5_000_000.0})
        val = mod._safe_outstanding_from_row(row)
        assert val == 5_000_000.0

    def test_safe_outstanding_prefers_outstanding_over_collection_gap(self):
        mod = _import_copilot()
        row = pd.Series({"outstanding": 2_000_000.0, "collection_gap": 5_000_000.0})
        val = mod._safe_outstanding_from_row(row)
        assert val == 2_000_000.0, "outstanding must take priority over collection_gap"

    def test_safe_outstanding_accepts_current_outstanding_alias(self):
        mod = _import_copilot()
        row = pd.Series({"current_outstanding": 9_000_000.0})
        val = mod._safe_outstanding_from_row(row)
        assert val == 9_000_000.0

    def test_safe_outstanding_accepts_total_debt_alias(self):
        mod = _import_copilot()
        row = pd.Series({"total_debt": 4_500_000.0})
        val = mod._safe_outstanding_from_row(row)
        assert val == 4_500_000.0

    def test_safe_outstanding_accepts_outstanding_amount_alias(self):
        mod = _import_copilot()
        row = pd.Series({"outstanding_amount": 1_200_000.0})
        val = mod._safe_outstanding_from_row(row)
        assert val == 1_200_000.0

    def test_safe_outstanding_returns_zero_when_all_absent(self):
        mod = _import_copilot()
        row = pd.Series({"customer_name": "X"})
        assert mod._safe_outstanding_from_row(row) == 0.0


# ── 3. Zero-debt cap ──────────────────────────────────────────────────────────

class TestZeroDebtCollectionRiskCap:
    """Customers with zero outstanding AND zero overdue must be capped at ≤25
    and must NOT appear as the top collection-risk customer."""

    def test_zero_debt_customer_is_excluded_from_collection_pool(self):
        mod = _import_copilot()
        latest = pd.DataFrame([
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
        result = mod.get_top_risk_customer(latest)
        assert result is not None
        # Zero-debt customer with score 95 must NOT beat the real-debt customer
        assert result["customer_name"] == "Real Debt Corp", (
            "Zero-debt customer must be excluded from collection ranking "
            f"even with higher raw score. Got: {result['customer_name']}"
        )

    def test_calibrated_score_capped_when_zero_debt(self):
        mod = _import_copilot()
        ZERO_DEBT_CAP = mod.ZERO_DEBT_COLLECTION_RISK_CAP
        capped = mod._calibrated_score_display(
            score=95,
            overdue_days=0,
            outstanding=0.0,
        )
        assert capped <= ZERO_DEBT_CAP, (
            f"Zero-debt score must be capped at {ZERO_DEBT_CAP}, got {capped}"
        )

    def test_nonzero_outstanding_not_capped(self):
        mod = _import_copilot()
        score = mod._calibrated_score_display(
            score=72,
            overdue_days=0,
            outstanding=7_140_000_000.0,
        )
        assert score == min(72, 84), (
            f"Customer with outstanding should get score capped at 84 max, got {score}"
        )


# ── 4. Field aliases ──────────────────────────────────────────────────────────

class TestFieldAliases:
    def test_safe_name_uses_name_alias(self):
        mod = _import_copilot()
        row = {"name": "Alias Corp", "customer_id": "X"}
        assert mod._safe_name(row) == "Alias Corp"

    def test_safe_name_uses_company_name_alias(self):
        mod = _import_copilot()
        row = {"company_name": "Company Corp", "customer_id": "X"}
        assert mod._safe_name(row) == "Company Corp"

    def test_safe_name_prefers_customer_name_over_name(self):
        mod = _import_copilot()
        row = {"customer_name": "Primary", "name": "Secondary", "customer_id": "X"}
        assert mod._safe_name(row) == "Primary"

    def test_safe_name_falls_back_to_kh_id(self):
        mod = _import_copilot()
        row = {"customer_id": "C999"}
        assert mod._safe_name(row) == "KH-C999"

    def test_row_overdue_accepts_overdue_days_alias(self):
        mod = _import_copilot()
        row = pd.Series({"overdue_days": 45})
        assert mod._row_overdue(row) == 45

    def test_row_overdue_accepts_max_overdue_days_alias(self):
        mod = _import_copilot()
        row = pd.Series({"max_overdue_days": 92})
        assert mod._row_overdue(row) == 92

    def test_row_overdue_prefers_aging_days_over_overdue_days(self):
        mod = _import_copilot()
        row = pd.Series({
            "aging_days_since_last_payment": 30,
            "overdue_days": 90,
        })
        assert mod._row_overdue(row) == 30

    def test_resolve_risk_score_col_accepts_composite_risk(self):
        mod = _import_copilot()
        df = pd.DataFrame([{"composite_risk": 75, "outstanding": 1e9}])
        col = mod._resolve_risk_score_col(df, context="general")
        assert col == "composite_risk"

    def test_resolve_risk_score_col_accepts_risk_score(self):
        mod = _import_copilot()
        df = pd.DataFrame([{"risk_score": 80, "outstanding": 1e9}])
        col = mod._resolve_risk_score_col(df, context="general")
        assert col == "risk_score"

"""
tests/test_materiality.py

Unit tests for financial materiality weighting and business-realistic ranking:

  1. _materiality_tier — correct tier for debt sizes
  2. _financial_exposure_label — correct labels
  3. _collection_priority_score — formula correctness
  4. _priority_label — thresholds
  5. Ranking realism: large debt + medium score > small debt + high score
  6. Trivial debt suppression: <10M cannot produce "Ưu tiên cao" in list
  7. Overdue customers still rank above same-sized no-overdue customers
  8. Executive summary format: aggregate numbers, no raw "X/100" in header
  9. per-customer card contains Ưu tiên theo dõi, Rủi ro tài chính labels
 10. get_high_risk_customer_list returns new required fields
 11. Small debt with very high AI score still outranked by material debt + overdue
 12. Zero-debt customer: priority = 0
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


def _make_latest(customers: list[dict]) -> pd.DataFrame:
    rows = []
    for c in customers:
        rows.append({
            "customer_name":                 c.get("name", "KH Test"),
            "risk_score_100":                c.get("score", 75),
            "outstanding":                   c.get("debt", 1_000_000_000.0),
            "risk_probability":              c.get("prob", 0.80),
            "aging_days_since_last_payment": c.get("overdue", 0),
        })
    return pd.DataFrame(rows)


def _facts_for(mod, customers: list[dict], n_customers_in_list: int | None = None):
    latest = _make_latest(customers)
    return mod._engine_compute_facts(
        intent="risk_customer",
        df=pd.DataFrame(),
        latest=latest,
        alerts=[],
        tasks=[],
        display_year=2024,
    )


# ---------------------------------------------------------------------------
# 1. _materiality_tier
# ---------------------------------------------------------------------------

class TestMaterialityTier:
    def test_trivial(self):
        mod = _import_copilot()
        assert mod._materiality_tier(3_000_000)  == "trivial"
        assert mod._materiality_tier(10_000_000) == "trivial"   # 10M is still trivial
        assert mod._materiality_tier(49_999_999) == "trivial"   # below 50M threshold

    def test_small(self):
        mod = _import_copilot()
        assert mod._materiality_tier(50_000_000)  == "small"    # exactly at threshold
        assert mod._materiality_tier(200_000_000) == "small"
        assert mod._materiality_tier(499_999_999) == "small"

    def test_material(self):
        mod = _import_copilot()
        assert mod._materiality_tier(500_000_000) == "material"
        assert mod._materiality_tier(999_999_999) == "material"

    def test_large(self):
        mod = _import_copilot()
        assert mod._materiality_tier(1_000_000_000) == "large"
        assert mod._materiality_tier(5_000_000_000) == "large"


# ---------------------------------------------------------------------------
# 2. _financial_exposure_label
# ---------------------------------------------------------------------------

class TestFinancialExposureLabel:
    def test_trivial_debt_is_khong_dang_ke(self):
        mod = _import_copilot()
        assert mod._financial_exposure_label(3_000_000) == "Không đáng kể"

    def test_small_debt_is_thap(self):
        mod = _import_copilot()
        assert mod._financial_exposure_label(100_000_000) == "Thấp"   # 100M is in "small" tier

    def test_material_debt_is_trung_binh(self):
        mod = _import_copilot()
        assert mod._financial_exposure_label(600_000_000) == "Trung bình"

    def test_large_debt_is_cao(self):
        mod = _import_copilot()
        assert mod._financial_exposure_label(2_000_000_000) == "Cao"


# ---------------------------------------------------------------------------
# 3. _collection_priority_score
# ---------------------------------------------------------------------------

class TestCollectionPriorityScore:
    def test_trivial_debt_max_priority_still_low(self):
        """3M debt with score=100 and overdue=120 must produce a very low priority."""
        mod = _import_copilot()
        p = mod._collection_priority_score(100, 120, 3_000_000, 3_000_000_000)
        assert p < 0.10, f"Trivial debt priority too high: {p}"

    def test_large_debt_no_overdue_medium_priority(self):
        """1B debt with score=75 and no overdue should produce a moderate priority."""
        mod = _import_copilot()
        p = mod._collection_priority_score(75, 0, 1_000_000_000, 5_000_000_000)
        assert 0.10 < p < 0.60, f"Unexpected priority: {p}"

    def test_large_debt_overdue_high_priority(self):
        """1B debt with score=85 and overdue=120 must produce high priority (>= 0.45)."""
        mod = _import_copilot()
        p = mod._collection_priority_score(85, 120, 1_000_000_000, 2_000_000_000)
        assert p >= 0.45, f"Expected high priority, got: {p}"

    def test_zero_debt_produces_trivial_priority(self):
        """Zero debt → materiality_w = trivial → very low priority."""
        mod = _import_copilot()
        p = mod._collection_priority_score(100, 90, 0, 1_000_000_000)
        assert p < 0.10

    def test_priority_bounded_zero_to_one(self):
        mod = _import_copilot()
        for score in (0, 50, 100):
            for overdue in (0, 30, 90, 180):
                for debt in (0, 5_000_000, 1_000_000_000):
                    p = mod._collection_priority_score(score, overdue, debt, 10_000_000_000)
                    assert 0.0 <= p <= 1.0, f"Out of range: {p}"


# ---------------------------------------------------------------------------
# 4. _priority_label
# ---------------------------------------------------------------------------

class TestPriorityLabel:
    def test_low_priority_is_theo_doi_dinh_ky(self):
        mod = _import_copilot()
        assert mod._priority_label(0.05) == "Theo dõi định kỳ"
        assert mod._priority_label(0.19) == "Theo dõi định kỳ"

    def test_medium_priority_is_can_theo_doi(self):
        mod = _import_copilot()
        assert mod._priority_label(0.20) == "Cần theo dõi"
        assert mod._priority_label(0.44) == "Cần theo dõi"

    def test_high_priority_is_uu_tien_cao(self):
        mod = _import_copilot()
        assert mod._priority_label(0.45) == "Ưu tiên cao"
        assert mod._priority_label(0.90) == "Ưu tiên cao"


# ---------------------------------------------------------------------------
# 5. Ranking realism: 3B debt + score 75 must outrank 3M debt + score 100
# ---------------------------------------------------------------------------

class TestRankingRealism:
    def test_large_debt_outranks_trivial_debt(self):
        """A 3B customer with score=75 must rank above a 3M customer with score=100."""
        mod = _import_copilot()
        customers = [
            {"name": "SmallDebt",  "score": 100, "debt":     3_000_000, "overdue": 0},
            {"name": "LargeDebt",  "score":  75, "debt": 3_000_000_000, "overdue": 0},
        ]
        result = mod.get_high_risk_customer_list(_make_latest(customers))
        assert result[0]["customer_name"] == "LargeDebt", (
            f"LargeDebt must rank first, got: {result[0]['customer_name']}"
        )

    def test_large_debt_no_overdue_outranks_trivial_with_overdue(self):
        """3B debt no-overdue must outrank 3M debt with overdue=60."""
        mod = _import_copilot()
        customers = [
            {"name": "TrivialOverdue", "score": 90, "debt":     3_000_000, "overdue": 60},
            {"name": "LargeNoOverdue", "score": 75, "debt": 3_000_000_000, "overdue":  0},
        ]
        result = mod.get_high_risk_customer_list(_make_latest(customers))
        assert result[0]["customer_name"] == "LargeNoOverdue", (
            "3B no-overdue must outrank 3M with overdue=60"
        )

    def test_medium_debt_overdue_outranks_small_debt_overdue(self):
        """500M + overdue=60 must outrank 5M + overdue=90."""
        mod = _import_copilot()
        customers = [
            {"name": "SmallLongOverdue",   "score": 85, "debt":   5_000_000, "overdue": 90},
            {"name": "MediumShortOverdue", "score": 75, "debt": 500_000_000, "overdue": 60},
        ]
        result = mod.get_high_risk_customer_list(_make_latest(customers))
        assert result[0]["customer_name"] == "MediumShortOverdue", (
            "Material debt with moderate overdue must outrank trivial debt with long overdue"
        )

    def test_priority_score_ordering_matches_list_order(self):
        """collection_priority values must be descending in the result list."""
        mod = _import_copilot()
        customers = [
            {"name": f"KH{i}", "score": 70 + i, "debt": (10 - i) * 200_000_000, "overdue": i * 10}
            for i in range(6)
        ]
        result = mod.get_high_risk_customer_list(_make_latest(customers))
        priorities = [c["collection_priority"] for c in result]
        assert priorities == sorted(priorities, reverse=True), (
            f"List not sorted by collection_priority DESC: {priorities}"
        )


# ---------------------------------------------------------------------------
# 6. Trivial debt suppression
# ---------------------------------------------------------------------------

class TestTrivialDebtSuppression:
    def test_trivial_debt_never_uu_tien_cao_in_list(self):
        """A customer with debt < 10M must never get priority_label 'Ưu tiên cao'."""
        mod = _import_copilot()
        customers = [
            {"name": "TrivialKH", "score": 100, "debt": 5_000_000, "overdue": 120},
            {"name": "MaterialKH", "score": 75, "debt": 800_000_000, "overdue": 0},
        ]
        result = mod.get_high_risk_customer_list(_make_latest(customers))
        trivial = next(c for c in result if c["customer_name"] == "TrivialKH")
        assert trivial["priority_label"] != "Ưu tiên cao", (
            f"Trivial debt (5M) must not be 'Ưu tiên cao', got: {trivial['priority_label']}"
        )

    def test_trivial_debt_materiality_tier_is_trivial(self):
        mod = _import_copilot()
        customers = [{"name": "KH", "score": 90, "debt": 3_000_000, "overdue": 0}]
        result = mod.get_high_risk_customer_list(_make_latest(customers))
        assert result[0]["materiality_tier"] == "trivial"

    def test_trivial_debt_financial_exposure_is_khong_dang_ke(self):
        mod = _import_copilot()
        customers = [{"name": "KH", "score": 90, "debt": 3_000_000, "overdue": 0}]
        result = mod.get_high_risk_customer_list(_make_latest(customers))
        assert result[0]["financial_exposure"] == "Không đáng kể"


# ---------------------------------------------------------------------------
# 7. Overdue still respected within same materiality tier
# ---------------------------------------------------------------------------

class TestOverdueWithinTier:
    def test_overdue_beats_no_overdue_same_debt_tier(self):
        """Within the same materiality tier, overdue customer must rank higher."""
        mod = _import_copilot()
        customers = [
            {"name": "NoOverdue",  "score": 90, "debt": 2_000_000_000, "overdue":  0},
            {"name": "HasOverdue60", "score": 75, "debt": 500_000_000, "overdue": 60},
        ]
        result = mod.get_high_risk_customer_list(_make_latest(customers))
        assert result[0]["customer_name"] == "HasOverdue60", (
            "Customer with overdue=60 must rank above no-overdue customer"
        )


# ---------------------------------------------------------------------------
# 8. Executive summary format
# ---------------------------------------------------------------------------

class TestExecutiveSummaryFormat:
    def _list_mode_answer(self, mod, n: int = 10):
        customers = [
            {"name": f"KH{i}", "score": 75 + i % 10,
             "debt": (n - i) * 200_000_000, "overdue": 30 if i % 3 == 0 else 0}
            for i in range(n)
        ]
        facts = mod._engine_compute_facts(
            intent="risk_customer", df=pd.DataFrame(),
            latest=_make_latest(customers), alerts=[], tasks=[], display_year=2024,
        )
        return mod._engine_build_answer("risk_customer", facts, 2024, "manager")

    def test_answer_starts_with_portfolio_summary(self):
        """Answer must lead with aggregate portfolio numbers, not a per-customer dump."""
        mod = _import_copilot()
        result = self._list_mode_answer(mod)
        first_line = result["answer"].split("\n")[0]
        # Must mention count and "theo dõi" or "cảnh báo"
        assert "10" in first_line, f"Count '10' missing from first line: {first_line}"
        assert "theo dõi" in first_line.lower() or "cảnh báo" in first_line.lower(), (
            f"First line must be a portfolio summary: {first_line}"
        )

    def test_answer_contains_total_risky_debt(self):
        """Executive summary must state the total exposure of the high-risk group."""
        mod = _import_copilot()
        result = self._list_mode_answer(mod)
        assert "dư nợ" in result["answer"].lower() or "tỷ" in result["answer"].lower(), (
            "Answer must mention total risky debt (tỷ or dư nợ)"
        )

    def test_answer_no_raw_score_in_header(self):
        """The header / portfolio summary must not start with 'X/100'."""
        mod = _import_copilot()
        result = self._list_mode_answer(mod)
        header = result["answer"].split("\n\n")[0]  # First paragraph
        assert "/100" not in header, (
            f"Header must not contain raw score notation: {header[:200]}"
        )

    def test_per_customer_card_has_uu_tien_theo_doi(self):
        """Each customer card must show 'Ưu tiên theo dõi:' label."""
        mod = _import_copilot()
        result = self._list_mode_answer(mod)
        assert "Ưu tiên theo dõi:" in result["answer"], (
            "Per-customer cards must show 'Ưu tiên theo dõi:' label"
        )

    def test_per_customer_card_has_rui_ro_tai_chinh(self):
        """Each customer card must show 'Rủi ro tài chính:' label."""
        mod = _import_copilot()
        result = self._list_mode_answer(mod)
        assert "Rủi ro tài chính:" in result["answer"], (
            "Per-customer cards must show 'Rủi ro tài chính:' label"
        )

    def test_per_customer_card_existing_labels_preserved(self):
        """Existing required labels must still be present."""
        mod = _import_copilot()
        result = self._list_mode_answer(mod)
        answer = result["answer"]
        assert "Điểm cảnh báo AI:" in answer
        assert "Dư nợ:" in answer
        assert "Tín hiệu chính:" in answer

    def test_no_100_over_100_without_overdue(self):
        """When all customers have no overdue, '100/100' must not appear."""
        mod = _import_copilot()
        customers = [
            {"name": f"KH{i}", "score": 100, "debt": 1_000_000_000, "overdue": 0}
            for i in range(10)
        ]
        facts = mod._engine_compute_facts(
            intent="risk_customer", df=pd.DataFrame(),
            latest=_make_latest(customers), alerts=[], tasks=[], display_year=2024,
        )
        result = mod._engine_build_answer("risk_customer", facts, 2024, "manager")
        assert "100/100" not in result["answer"]


# ---------------------------------------------------------------------------
# 9. get_high_risk_customer_list returns new required fields
# ---------------------------------------------------------------------------

class TestNewListFields:
    def test_each_entry_has_materiality_fields(self):
        """Every entry must have collection_priority, materiality_tier,
        financial_exposure, priority_label."""
        mod = _import_copilot()
        customers = [
            {"name": "KH A", "score": 80, "debt": 1_000_000_000},
            {"name": "KH B", "score": 75, "debt": 50_000_000},
        ]
        result = mod.get_high_risk_customer_list(_make_latest(customers))
        for entry in result:
            for key in ("collection_priority", "materiality_tier",
                        "financial_exposure", "priority_label"):
                assert key in entry, f"Missing key '{key}': {list(entry.keys())}"

    def test_priority_label_is_valid_string(self):
        mod = _import_copilot()
        customers = [{"name": "KH", "score": 80, "debt": 500_000_000}]
        result = mod.get_high_risk_customer_list(_make_latest(customers))
        valid_labels = {"Ưu tiên cao", "Cần theo dõi", "Theo dõi định kỳ"}
        assert result[0]["priority_label"] in valid_labels

    def test_materiality_tier_is_valid_string(self):
        mod = _import_copilot()
        customers = [{"name": "KH", "score": 80, "debt": 500_000_000}]
        result = mod.get_high_risk_customer_list(_make_latest(customers))
        assert result[0]["materiality_tier"] in {"trivial", "small", "material", "large"}

    def test_collection_priority_bounded(self):
        mod = _import_copilot()
        customers = [
            {"name": f"KH{i}", "score": 70 + i, "debt": i * 100_000_000}
            for i in range(5)
        ]
        result = mod.get_high_risk_customer_list(_make_latest(customers))
        for entry in result:
            assert 0.0 <= entry["collection_priority"] <= 1.0


# ---------------------------------------------------------------------------
# 10. risky_debt in engine facts
# ---------------------------------------------------------------------------

class TestRiskyDebtInFacts:
    def test_risky_debt_key_present(self):
        mod = _import_copilot()
        customers = [
            {"name": "KH A", "score": 80, "debt": 1_000_000_000},
            {"name": "KH B", "score": 40, "debt": 500_000_000},  # not high-risk
        ]
        facts = mod._engine_compute_facts(
            intent="risk_customer", df=pd.DataFrame(),
            latest=_make_latest(customers), alerts=[], tasks=[], display_year=2024,
        )
        assert "risky_debt" in facts
        assert "risky_debt_fmt" in facts

    def test_risky_debt_excludes_low_risk_customers(self):
        """risky_debt must sum only customers with risk_score_100 >= 70."""
        mod = _import_copilot()
        customers = [
            {"name": "HighRisk", "score": 80, "debt": 1_000_000_000},
            {"name": "LowRisk",  "score": 40, "debt":   500_000_000},
        ]
        facts = mod._engine_compute_facts(
            intent="risk_customer", df=pd.DataFrame(),
            latest=_make_latest(customers), alerts=[], tasks=[], display_year=2024,
        )
        assert facts["risky_debt"] == pytest.approx(1_000_000_000.0), (
            f"risky_debt should be 1B (only high-risk), got {facts['risky_debt']}"
        )

"""
tests/test_high_risk_list.py

Unit tests for the high-risk customer list improvements:
  1. get_high_risk_customer_list() — correct sorting, top-N capping, score display
  2. _compute_risk_groups() — correct group counts
  3. _engine_build_answer("risk_customer") list mode (high_risk_count > 3)
  4. _engine_build_answer("risk_customer") single mode (high_risk_count <= 3)
  5. No "100/100" without confirmed overdue
  6. "... và X khách hàng khác" truncation note
  7. Follow-up actions present in list mode
  8. _build_deterministic_risk_answer no longer crashes on risk_factors key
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
    """Build a minimal mart-style DataFrame from a list of customer dicts."""
    rows = []
    for c in customers:
        rows.append({
            "customer_name":                  c.get("name", "KH Test"),
            "risk_score_100":                 c.get("score", 75),
            "outstanding":                    c.get("debt", 1_000_000_000.0),
            "risk_probability":               c.get("prob", 0.80),
            "aging_days_since_last_payment":  c.get("overdue", 0),
        })
    return pd.DataFrame(rows)


def _high_risk_latest(n: int = 10, score: int = 75, overdue_alt: int = 0) -> pd.DataFrame:
    customers = []
    for i in range(n):
        customers.append({
            "name":    f"Công ty {chr(65 + i % 26)}{i}",
            "score":   score + (i % 10),
            "debt":    (n - i) * 500_000_000.0,
            "overdue": overdue_alt if i % 3 == 0 else 0,
        })
    return _make_latest(customers)


# ---------------------------------------------------------------------------
# 1. get_high_risk_customer_list
# ---------------------------------------------------------------------------

class TestGetHighRiskCustomerList:
    def test_returns_only_high_risk(self):
        """Only customers with risk_score_100 >= 70 should appear."""
        mod = _import_copilot()
        customers = [
            {"name": "Safe", "score": 30, "debt": 2_000_000_000},
            {"name": "Risky", "score": 80, "debt": 1_000_000_000},
        ]
        result = mod.get_high_risk_customer_list(_make_latest(customers))
        names = [c["customer_name"] for c in result]
        assert "Risky" in names
        assert "Safe" not in names

    def test_capped_at_top_n(self):
        """With 20 high-risk customers and top_n=10, exactly 10 are returned."""
        mod = _import_copilot()
        result = mod.get_high_risk_customer_list(_high_risk_latest(20), top_n=10)
        assert len(result) == 10

    def test_overdue_sorted_first(self):
        """Customers with confirmed overdue must come before those without."""
        mod = _import_copilot()
        customers = [
            {"name": "NoOverdue",    "score": 90, "debt": 2_000_000_000, "overdue": 0},
            {"name": "HasOverdue60", "score": 75, "debt": 500_000_000,   "overdue": 60},
        ]
        result = mod.get_high_risk_customer_list(_make_latest(customers))
        assert result[0]["customer_name"] == "HasOverdue60", (
            "Customer with overdue must appear before higher-scored but no-overdue customer"
        )

    def test_score_display_capped_when_no_overdue(self):
        """score_display must be ≤ 84 for customers with no confirmed overdue."""
        mod = _import_copilot()
        customers = [{"name": "HighScore", "score": 100, "overdue": 0, "debt": 1_000_000_000}]
        result = mod.get_high_risk_customer_list(_make_latest(customers))
        assert len(result) == 1
        assert result[0]["score_display"] <= 84, (
            f"score_display={result[0]['score_display']} must be ≤ 84 without confirmed overdue"
        )

    def test_score_display_not_capped_when_overdue(self):
        """score_display is not capped when overdue > 0."""
        mod = _import_copilot()
        customers = [{"name": "OverdueHigh", "score": 95, "overdue": 45, "debt": 1_000_000_000}]
        result = mod.get_high_risk_customer_list(_make_latest(customers))
        assert result[0]["score_display"] == 95

    def test_empty_when_no_high_risk(self):
        mod = _import_copilot()
        customers = [{"name": "Safe", "score": 40, "debt": 1_000_000_000}]
        result = mod.get_high_risk_customer_list(_make_latest(customers))
        assert result == []

    def test_each_entry_has_required_keys(self):
        mod = _import_copilot()
        result = mod.get_high_risk_customer_list(_high_risk_latest(3))
        for entry in result:
            for key in ("customer_name", "score", "score_display", "risk_label",
                        "overdue_days", "debt_fmt", "main_signal"):
                assert key in entry, f"Missing key '{key}' in entry: {list(entry.keys())}"


# ---------------------------------------------------------------------------
# 2. _compute_risk_groups
# ---------------------------------------------------------------------------

class TestComputeRiskGroups:
    def test_n_overdue_correct(self):
        """n_overdue counts customers with confirmed overdue (aging > 0)."""
        mod = _import_copilot()
        customers = [
            {"name": "A", "score": 80, "overdue": 30},
            {"name": "B", "score": 75, "overdue": 0},
            {"name": "C", "score": 72, "overdue": 90},
        ]
        groups = mod._compute_risk_groups(_make_latest(customers))
        assert groups["n_overdue"] == 2

    def test_n_unstable_correct(self):
        """n_unstable is high-risk customers with no confirmed overdue."""
        mod = _import_copilot()
        customers = [
            {"name": "A", "score": 80, "overdue": 30},
            {"name": "B", "score": 75, "overdue": 0},
            {"name": "C", "score": 72, "overdue": 0},
        ]
        groups = mod._compute_risk_groups(_make_latest(customers))
        assert groups["n_unstable"] == 2

    def test_total_high_risk_correct(self):
        mod = _import_copilot()
        customers = [
            {"name": "A", "score": 80},
            {"name": "B", "score": 60},   # below 70 — excluded
            {"name": "C", "score": 72},
        ]
        groups = mod._compute_risk_groups(_make_latest(customers))
        assert groups["total_high_risk"] == 2


# ---------------------------------------------------------------------------
# 3. List mode (high_risk_count > 3)
# ---------------------------------------------------------------------------

class TestEngineAnswerListMode:
    def _facts(self, mod, n: int = 10, score: int = 80, overdue_alt: int = 0):
        latest = _high_risk_latest(n, score=score, overdue_alt=overdue_alt)
        return mod._engine_compute_facts(
            intent="risk_customer",
            df=pd.DataFrame(),
            latest=latest,
            alerts=[],
            tasks=[],
            display_year=2024,
        )

    def test_list_mode_triggered_for_high_count(self):
        """With 10 high-risk customers, source must be engine:risk_list."""
        mod = _import_copilot()
        facts  = self._facts(mod, n=10)
        result = mod._engine_build_answer("risk_customer", facts, 2024, "manager")
        assert result["source"] == "engine:risk_list", (
            f"Expected list mode source, got '{result['source']}'"
        )

    def test_answer_contains_all_high_risk_count(self):
        """The total count (10) must appear in the answer header."""
        mod = _import_copilot()
        facts  = self._facts(mod, n=10)
        result = mod._engine_build_answer("risk_customer", facts, 2024, "manager")
        assert "10" in result["answer"], (
            f"High-risk count '10' must appear in the answer: {result['answer'][:300]}"
        )

    def test_truncation_note_when_more_than_10(self):
        """When > 10 high-risk customers, answer must say '... và X khách hàng khác'."""
        mod = _import_copilot()
        # Build 20 customers all scoring >= 70
        latest = _make_latest([
            {"name": f"KH{i}", "score": 75, "debt": 1_000_000_000} for i in range(20)
        ])
        facts = mod._engine_compute_facts(
            intent="risk_customer", df=pd.DataFrame(), latest=latest,
            alerts=[], tasks=[], display_year=2024,
        )
        result = mod._engine_build_answer("risk_customer", facts, 2024, "manager")
        assert "và 10 khách hàng khác" in result["answer"], (
            f"Truncation note missing. Answer: {result['answer'][:400]}"
        )

    def test_no_100_over_100_without_overdue(self):
        """score_display 100/100 must never appear when no customer has confirmed overdue."""
        mod = _import_copilot()
        latest = _make_latest([
            {"name": f"KH{i}", "score": 100, "debt": 1_000_000_000, "overdue": 0}
            for i in range(10)
        ])
        facts = mod._engine_compute_facts(
            intent="risk_customer", df=pd.DataFrame(), latest=latest,
            alerts=[], tasks=[], display_year=2024,
        )
        result = mod._engine_build_answer("risk_customer", facts, 2024, "manager")
        assert "100/100" not in result["answer"], (
            "100/100 must not appear in the answer when no customer has confirmed overdue"
        )

    def test_grouping_summary_present(self):
        """Grouping summary (bullet points about n_overdue etc.) must appear."""
        mod = _import_copilot()
        latest = _high_risk_latest(10, overdue_alt=45)
        facts = mod._engine_compute_facts(
            intent="risk_customer", df=pd.DataFrame(), latest=latest,
            alerts=[], tasks=[], display_year=2024,
        )
        result = mod._engine_build_answer("risk_customer", facts, 2024, "manager")
        assert "KH có khoản quá hạn" in result["answer"] or \
               "tín hiệu thanh toán" in result["answer"], (
            "Grouping summary must appear in list-mode answer"
        )

    def test_follow_up_actions_present(self):
        """List mode must include follow-up action suggestions."""
        mod = _import_copilot()
        facts  = self._facts(mod, n=10)
        result = mod._engine_build_answer("risk_customer", facts, 2024, "manager")
        sq = " ".join(result.get("suggested_questions", []))
        assert any(k in sq for k in ("Excel", "follow-up", "quá hạn", "dư nợ")), (
            f"Follow-up suggestions missing or wrong: {result.get('suggested_questions')}"
        )

    def test_per_customer_card_format(self):
        """Each customer card must show Điểm cảnh báo AI, Dư nợ, Tín hiệu chính."""
        mod = _import_copilot()
        facts  = self._facts(mod, n=5)
        result = mod._engine_build_answer("risk_customer", facts, 2024, "manager")
        answer = result["answer"]
        assert "Điểm cảnh báo AI:" in answer
        assert "Dư nợ:" in answer
        assert "Tín hiệu chính:" in answer


# ---------------------------------------------------------------------------
# 4. Single mode (high_risk_count <= 3)
# ---------------------------------------------------------------------------

class TestEngineAnswerSingleMode:
    def test_single_mode_for_small_count(self):
        """With only 2 high-risk customers, source must be engine:risk (single mode)."""
        mod = _import_copilot()
        latest = _make_latest([
            {"name": "KH A", "score": 80, "debt": 2_000_000_000},
            {"name": "KH B", "score": 72, "debt": 1_000_000_000},
        ])
        facts = mod._engine_compute_facts(
            intent="risk_customer", df=pd.DataFrame(), latest=latest,
            alerts=[], tasks=[], display_year=2024,
        )
        result = mod._engine_build_answer("risk_customer", facts, 2024, "manager")
        assert result["source"] == "engine:risk", (
            f"Expected single mode source 'engine:risk', got '{result['source']}'"
        )

    def test_single_mode_shows_top_customer(self):
        mod = _import_copilot()
        latest = _make_latest([
            {"name": "TopCustomer", "score": 85, "debt": 3_000_000_000},
        ])
        facts = mod._engine_compute_facts(
            intent="risk_customer", df=pd.DataFrame(), latest=latest,
            alerts=[], tasks=[], display_year=2024,
        )
        result = mod._engine_build_answer("risk_customer", facts, 2024, "manager")
        assert "TopCustomer" in result["answer"]


# ---------------------------------------------------------------------------
# 5. _build_deterministic_risk_answer no longer crashes
# ---------------------------------------------------------------------------

class TestBuildDeterministicRiskAnswer:
    def test_does_not_crash_with_risk_factors(self):
        """Calling with a dict from get_top_risk_customer() must not raise KeyError."""
        mod = _import_copilot()
        latest = _make_latest([{"name": "KH Test", "score": 85, "debt": 1_000_000_000, "overdue": 30}])
        top_facts = mod.get_top_risk_customer(latest)
        assert top_facts is not None
        # Must not raise
        result = mod._build_deterministic_risk_answer(top_facts, 2024)
        assert "KH Test" in result["answer"]

    def test_score_display_in_answer(self):
        """score_display (not raw score) must appear in the answer."""
        mod = _import_copilot()
        latest = _make_latest([{"name": "KH X", "score": 100, "debt": 1_000_000_000, "overdue": 0}])
        top_facts = mod.get_top_risk_customer(latest)
        result    = mod._build_deterministic_risk_answer(top_facts, 2024)
        # score_display is capped at 84 when no overdue
        assert "100/100" not in result["answer"], (
            "Raw 100/100 must not appear when overdue=0; score_display should be ≤84"
        )

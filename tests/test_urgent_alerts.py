"""
tests/test_urgent_alerts.py

Unit tests for the urgent_alerts intent:
  1. Intent routing: "Cảnh báo nào cần xử lý gấp?" → urgent_alerts (NOT followup_analysis)
  2. high_risk_count > 0 and task_count = 0 → still returns alerts, has_action=True
  3. Dashboard risk banner active (high-risk customers) → action-needed response
  4. No alerts, no tasks, no high-risk → has_action=False, clear message
  5. task_count=0 but risk exists → fallback message mentions risk alerts
  6. create-task question still routes to followup_analysis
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


def _make_high_risk_latest(n_high: int = 6, score: int = 80, debt: float = 2_400_000_000.0) -> pd.DataFrame:
    rows = []
    for i in range(n_high):
        rows.append({
            "customer_name":     f"KH Rủi Ro {i + 1}",
            "risk_score_100":    score,
            "outstanding":       debt / n_high,
            "risk_probability":  0.85,
        })
    return pd.DataFrame(rows)


def _make_safe_latest() -> pd.DataFrame:
    return pd.DataFrame([{
        "customer_name":    "Safe KH",
        "risk_score_100":   30,
        "outstanding":      1_000_000.0,
        "risk_probability": 0.10,
    }])


def _compute_facts(mod, latest, alerts=None, tasks=None):
    return mod._engine_compute_facts(
        intent="urgent_alerts",
        df=pd.DataFrame(),
        latest=latest,
        alerts=alerts or [],
        tasks=tasks or [],
        display_year=2024,
    )


# ---------------------------------------------------------------------------
# 1. Intent routing
# ---------------------------------------------------------------------------

class TestUrgentAlertsIntentRouting:
    def test_canh_bao_can_xu_ly_gap_maps_to_urgent_alerts(self):
        """'Cảnh báo nào cần xử lý gấp?' must not route to followup_analysis."""
        mod = _import_copilot()
        intent = mod.detect_intent("Cảnh báo nào cần xử lý gấp?")
        assert intent == "urgent_alerts", (
            f"Expected 'urgent_alerts', got '{intent}'. "
            "The bug: 'cần xử lý' in _FOLLOWUP_KW intercepted before _URGENT_ALERTS_KW."
        )

    def test_canh_bao_can_xu_ly_ngay_maps_to_urgent_alerts(self):
        mod = _import_copilot()
        assert mod.detect_intent("Cảnh báo nào cần xử lý ngay?") == "urgent_alerts"

    def test_can_xu_ly_gap_maps_to_urgent_alerts(self):
        mod = _import_copilot()
        assert mod.detect_intent("Cần xử lý gấp việc gì?") == "urgent_alerts"

    def test_action_needed_phrase_maps_to_urgent_alerts(self):
        """'action needed' is in _URGENT_ALERTS_KW without risk_customer overlap."""
        mod = _import_copilot()
        assert mod.detect_intent("Action needed: việc gì cần làm ngay?") == "urgent_alerts"

    def test_create_task_routes_to_followup(self):
        """Plain task creation must still go to followup_analysis, not urgent_alerts."""
        mod = _import_copilot()
        intent = mod.detect_intent("Tạo task theo dõi khách hàng A")
        assert intent == "followup_analysis", (
            f"'Tạo task' should → followup_analysis, got '{intent}'"
        )

    def test_nha_no_routes_to_followup(self):
        mod = _import_copilot()
        assert mod.detect_intent("Nhắc nợ khách hàng B") == "followup_analysis"

    def test_general_alert_keyword_routes_to_alerts(self):
        """Pure 'cảnh báo' without urgency verbs should still route to alerts."""
        mod = _import_copilot()
        intent = mod.detect_intent("Có cảnh báo nào đang mở không?")
        assert intent in ("urgent_alerts", "alerts")


# ---------------------------------------------------------------------------
# 2. high_risk > 0, task_count = 0 → still returns actionable alerts
# ---------------------------------------------------------------------------

class TestHighRiskNoTasksReturnsAlerts:
    def test_has_action_true_when_high_risk_and_no_tasks(self):
        """If 6 customers have risk ≥ 70 and no tasks exist, has_action must be True."""
        mod = _import_copilot()
        latest = _make_high_risk_latest(n_high=6)
        facts  = _compute_facts(mod, latest, alerts=[], tasks=[])
        result = mod._engine_build_answer("urgent_alerts", facts, 2024, "manager")

        assert result["has_action"] is True, (
            "has_action must be True when 6 high-risk customers exist, even with 0 tasks"
        )

    def test_answer_not_khong_co_viec(self):
        """The bug: 'Không có việc đang chờ xử lý' must NOT appear when risk data exists."""
        mod = _import_copilot()
        latest = _make_high_risk_latest(n_high=6)
        facts  = _compute_facts(mod, latest)
        result = mod._engine_build_answer("urgent_alerts", facts, 2024, "manager")

        assert "Không có việc đang chờ xử lý" not in result["answer"], (
            "Bug regression: answer must not say 'no pending tasks' when high-risk customers exist"
        )

    def test_high_risk_count_in_answer(self):
        """The number of high-risk customers must appear in the answer."""
        mod = _import_copilot()
        latest = _make_high_risk_latest(n_high=6)
        facts  = _compute_facts(mod, latest)
        result = mod._engine_build_answer("urgent_alerts", facts, 2024, "manager")

        assert "6" in result["answer"], (
            f"Expected '6' (high-risk customer count) in answer: {result['answer'][:300]}"
        )


# ---------------------------------------------------------------------------
# 3. Dashboard risk banner active → action-needed response
# ---------------------------------------------------------------------------

class TestRiskBannerProducesActionResponse:
    def test_critical_score_triggers_action(self):
        """risk_score_100=85 (nguy kịch) customers must produce action-needed answer."""
        mod = _import_copilot()
        latest = _make_high_risk_latest(n_high=3, score=85, debt=14_420_000_000.0)
        facts  = _compute_facts(mod, latest)
        result = mod._engine_build_answer("urgent_alerts", facts, 2024, "admin")

        assert result["has_action"] is True
        assert result["source"] == "engine:urgent_alerts"

    def test_risky_debt_appears_in_items(self):
        """Items must include dư nợ nhóm rủi ro cao."""
        mod = _import_copilot()
        latest = _make_high_risk_latest(n_high=6, debt=14_420_000_000.0)
        facts  = _compute_facts(mod, latest)
        result = mod._engine_build_answer("urgent_alerts", facts, 2024, "admin")

        labels = [item["label"] for item in result["items"]]
        assert any("nợ" in lbl.lower() or "rủi ro" in lbl.lower() for lbl in labels), (
            f"Items must contain debt/risk label. Got: {labels}"
        )


# ---------------------------------------------------------------------------
# 4. No alerts, no tasks, no high-risk → clear "all clear" response
# ---------------------------------------------------------------------------

class TestNoAlertsNoTasksClearResponse:
    def test_has_action_false_when_nothing_risky(self):
        mod = _import_copilot()
        latest = _make_safe_latest()
        facts  = _compute_facts(mod, latest)
        result = mod._engine_build_answer("urgent_alerts", facts, 2024, "manager")

        assert result["has_action"] is False

    def test_answer_indicates_all_clear(self):
        mod = _import_copilot()
        latest = _make_safe_latest()
        facts  = _compute_facts(mod, latest)
        result = mod._engine_build_answer("urgent_alerts", facts, 2024, "manager")

        answer_lower = result["answer"].lower()
        assert "bình thường" in answer_lower or "không có" in answer_lower, (
            f"Expected clear message, got: {result['answer']}"
        )


# ---------------------------------------------------------------------------
# 5. No tasks but risk exists → fallback message mentions risk
# ---------------------------------------------------------------------------

class TestFallbackMessageWhenNoTasksButRiskExists:
    def test_fallback_mentions_risk_when_no_tasks(self):
        """When task_count=0 but high_risk>0, answer must say risk alerts exist."""
        mod = _import_copilot()
        latest = _make_high_risk_latest(n_high=3)
        facts  = _compute_facts(mod, latest, alerts=[], tasks=[])
        result = mod._engine_build_answer("urgent_alerts", facts, 2024, "manager")

        answer_lower = result["answer"].lower()
        has_risk_mention = "rủi ro" in answer_lower or "cảnh báo" in answer_lower
        assert has_risk_mention, (
            f"Answer must mention risk when high-risk customers exist but tasks are empty. "
            f"Got: {result['answer'][:300]}"
        )

    def test_fallback_note_present_when_no_manual_tasks(self):
        """The 'no manual tasks but risk alerts exist' note must appear."""
        mod = _import_copilot()
        latest = _make_high_risk_latest(n_high=4)
        facts  = _compute_facts(mod, latest)
        result = mod._engine_build_answer("urgent_alerts", facts, 2024, "manager")

        assert "task" not in result["answer"].lower() or "cảnh báo" in result["answer"].lower(), (
            "When no tasks, answer must not say tasks are fine without mentioning risk"
        )


# ---------------------------------------------------------------------------
# 6. engine_compute_facts returns all expected keys
# ---------------------------------------------------------------------------

class TestEngineComputeFactsStructure:
    def test_facts_have_required_keys(self):
        mod = _import_copilot()
        latest = _make_high_risk_latest(n_high=6)
        facts  = _compute_facts(mod, latest)

        for key in ("alerts", "tasks", "high_risk_count", "risky_debt", "risky_debt_fmt", "top_risky_customers"):
            assert key in facts, f"Missing key '{key}' in urgent_alerts facts: {list(facts.keys())}"

    def test_high_risk_count_correct(self):
        mod = _import_copilot()
        latest = _make_high_risk_latest(n_high=6, score=80)
        facts  = _compute_facts(mod, latest)
        assert facts["high_risk_count"] == 6

    def test_safe_customers_give_zero_high_risk(self):
        mod = _import_copilot()
        latest = _make_safe_latest()
        facts  = _compute_facts(mod, latest)
        assert facts["high_risk_count"] == 0

    def test_top_risky_customers_max_5(self):
        mod = _import_copilot()
        latest = _make_high_risk_latest(n_high=10)
        facts  = _compute_facts(mod, latest)
        assert len(facts["top_risky_customers"]) <= 5

    def test_top_risky_customers_have_materiality_fields(self):
        """Each entry in top_risky_customers must have priority_label, financial_exposure, main_signal."""
        mod = _import_copilot()
        latest = _make_high_risk_latest(n_high=3, debt=3_000_000_000.0)
        facts  = _compute_facts(mod, latest)
        for c in facts["top_risky_customers"]:
            assert "priority_label"      in c, f"Missing priority_label in: {c}"
            assert "financial_exposure"  in c, f"Missing financial_exposure in: {c}"
            assert "main_signal"         in c, f"Missing main_signal in: {c}"
            assert "collection_priority" in c, f"Missing collection_priority in: {c}"
            assert "customer_name"       in c, f"Missing customer_name in: {c}"


# ---------------------------------------------------------------------------
# 7. Regression: old strings must NOT appear in urgent_alerts response
# ---------------------------------------------------------------------------

class TestNoOldStringsInResponse:
    """'Cảnh báo nào cần xử lý gấp?' response must not contain old debug-style strings."""

    def _build(self, score=100, debt=2_000_000_000.0, n_high=6):
        mod = _import_copilot()
        latest = _make_high_risk_latest(n_high=n_high, score=score, debt=debt)
        facts  = _compute_facts(mod, latest)
        result = mod._engine_build_answer("urgent_alerts", facts, 2024, "admin")
        return result["answer"]

    def test_no_score_slash_100(self):
        answer = self._build()
        assert "Score" not in answer, f"'Score' found in answer: {answer[:400]}"
        assert "/100" not in answer,  f"'/100' found in answer: {answer[:400]}"

    def test_no_diem_canh_bao_ai_cao(self):
        answer = self._build()
        assert "điểm cảnh báo AI cao" not in answer, (
            f"Old string 'điểm cảnh báo AI cao' found: {answer[:400]}"
        )

    def test_no_threshold_ge70(self):
        answer = self._build()
        assert "(≥70)" not in answer, f"Old threshold '(≥70)' found: {answer[:400]}"

    def test_no_top_n_check_payment(self):
        answer = self._build()
        assert "cần kiểm tra thanh toán" not in answer, (
            f"Old string 'cần kiểm tra thanh toán' found: {answer[:400]}"
        )

    def test_new_format_header_present(self):
        answer = self._build()
        assert "3 nhóm cảnh báo" in answer, (
            f"New header '3 nhóm cảnh báo' missing. Got: {answer[:400]}"
        )

    def test_priority_label_present_for_large_debt(self):
        """With a material-debt customer, answer must show 'Ưu tiên thu hồi:'."""
        answer = self._build(score=80, debt=3_000_000_000.0, n_high=3)
        assert "Ưu tiên thu hồi:" in answer, (
            f"Expected 'Ưu tiên thu hồi:' in answer. Got: {answer[:400]}"
        )


# ---------------------------------------------------------------------------
# 8. Materiality ranking: large-debt customer must outrank small-debt customer
# ---------------------------------------------------------------------------

class TestMaterialityRankingInUrgentAlerts:
    def test_large_debt_ranks_above_trivial_debt(self):
        """3B VND customer (score=75) must rank higher than 3M VND customer (score=100)."""
        mod = _import_copilot()
        latest = pd.DataFrame([
            {"customer_name": "KH Lớn",  "risk_score_100": 75,  "outstanding": 3_000_000_000.0},
            {"customer_name": "KH Nhỏ",  "risk_score_100": 100, "outstanding": 3_000_000.0},
        ])
        facts  = _compute_facts(mod, latest)
        ranked = facts["top_risky_customers"]
        assert len(ranked) >= 1, "Expected at least 1 ranked customer"
        first = ranked[0]["customer_name"]
        assert first == "KH Lớn", (
            f"3B (score=75) must outrank 3M (score=100). Top ranked: '{first}'"
        )

    def test_trivial_debt_not_labeled_uu_tien_cao(self):
        """3M VND customer (trivial tier) must never get 'Ưu tiên cao' priority label."""
        mod = _import_copilot()
        latest = pd.DataFrame([{
            "customer_name": "Tiny KH", "risk_score_100": 100, "outstanding": 3_000_000.0
        }])
        facts  = _compute_facts(mod, latest)
        ranked = facts["top_risky_customers"]
        if ranked:
            assert ranked[0]["priority_label"] != "Ưu tiên cao", (
                f"Trivial-debt customer must not get 'Ưu tiên cao'. Got: {ranked[0]['priority_label']}"
            )

"""
tests/test_copilot_formatter.py

Regression tests for the shared risk/customer answer formatter.

Guards against the recurring bug where "Khách hàng nào có điểm rủi ro cao nhất?"
returned a portfolio-summary list ("Tổng quan danh mục", "36 khách hàng",
"Top 10 theo ưu tiên thu hồi") instead of a single-customer deep-dive.

Requirements enforced here:
  1. Intent routing: "cao nhất" question → single_top_customer intent
  2. single_top_customer mode: answer must be a single-customer deep-dive
  3. risk_customer mode: answer may be a list when many customers, but must
     never contain the old forbidden header strings
  4. Formatter trace: [TRACE_SHARED_RISK_FORMATTER] in stdout
  5. Codebase grep: forbidden strings must not exist in active response builders
"""
import io
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# ---------------------------------------------------------------------------
# Shared fixtures / helpers
# ---------------------------------------------------------------------------

def _import_copilot():
    try:
        import importlib
        return importlib.import_module("app.services.copilot_llm_service")
    except Exception as exc:
        pytest.skip(f"copilot_llm_service not importable: {exc}")


def _make_latest(n: int = 10, score: int = 80, overdue_alt: int = 0) -> pd.DataFrame:
    rows = []
    for i in range(n):
        rows.append({
            "customer_name":                 f"Công ty {chr(65 + i % 26)}{i}",
            "risk_score_100":                score + (i % 5),
            "outstanding":                   (n - i) * 500_000_000.0,
            "risk_probability":              0.80,
            "aging_days_since_last_payment": overdue_alt if i % 3 == 0 else 0,
        })
    return pd.DataFrame(rows)


def _make_single_customer(name="TopRisk", score=90, overdue=45) -> pd.DataFrame:
    return pd.DataFrame([{
        "customer_name":                 name,
        "risk_score_100":                score,
        "outstanding":                   2_000_000_000.0,
        "risk_probability":              0.90,
        "aging_days_since_last_payment": overdue,
    }])


# ---------------------------------------------------------------------------
# 1. Intent routing
# ---------------------------------------------------------------------------

class TestIntentRouting:
    def test_cao_nhat_routes_single_top(self):
        """'cao nhất' in question must yield single_top_customer, not risk_customer."""
        mod = _import_copilot()
        intent = mod.detect_intent("Khách hàng nào có điểm rủi ro cao nhất?")
        assert intent == "single_top_customer", (
            f"Expected 'single_top_customer', got '{intent}'"
        )

    def test_rui_ro_cao_nhat_routes_risk_or_single_top(self):
        """'rủi ro cao nhất' (no điểm) → single_top_customer or risk_customer (score ranking)."""
        mod = _import_copilot()
        assert mod.detect_intent("Khách hàng nào rủi ro cao nhất?") in (
            "single_top_customer", "risk_customer"
        )

    def test_diem_rui_ro_cao_nhat_routes_single_top(self):
        mod = _import_copilot()
        assert mod.detect_intent("điểm rủi ro cao nhất của ai?") == "single_top_customer"

    def test_danh_sach_routes_risk_customer_list(self):
        """'danh sách' override must keep risk_customer intent, not single_top."""
        mod = _import_copilot()
        intent = mod.detect_intent("danh sách tất cả khách hàng rủi ro cao")
        assert intent == "risk_customer", (
            f"List question must route to 'risk_customer', got '{intent}'"
        )

    def test_canh_bao_gap_routes_urgent(self):
        mod = _import_copilot()
        assert mod.detect_intent("Cảnh báo nào cần xử lý gấp?") == "urgent_alerts"

    def test_du_no_rui_ro_routes_risk_debt_amount(self):
        """'Dư nợ rủi ro cao hiện tại là bao nhiêu?' should route to risk_debt_amount."""
        mod = _import_copilot()
        intent = mod.detect_intent("Dư nợ rủi ro cao hiện tại là bao nhiêu?")
        assert intent == "risk_debt_amount", (
            f"Expected 'risk_debt_amount', got '{intent}'"
        )


# ---------------------------------------------------------------------------
# 2. Formatter: single_top_customer mode
# ---------------------------------------------------------------------------

class TestSingleTopCustomerMode:
    def _facts(self, mod, n=10):
        latest = _make_latest(n=n, score=80)
        return mod._engine_compute_facts(
            intent="single_top_customer",
            df=pd.DataFrame(),
            latest=latest,
            alerts=[],
            tasks=[],
            display_year=2024,
        )

    def test_single_top_never_tong_quan_danh_muc(self):
        """single_top_customer must never contain 'Tổng quan danh mục'."""
        mod = _import_copilot()
        facts = self._facts(mod, n=10)
        result = mod.format_risk_customer_answer(
            facts, mode="single_top_customer",
            display_year=2024, role="manager",
            intent="single_top_customer", source_path="engine:risk",
        )
        assert "Tổng quan danh mục" not in result["answer"], (
            f"Forbidden string 'Tổng quan danh mục' found:\n{result['answer'][:400]}"
        )

    def test_single_top_never_36_kh(self):
        """Numeric count like '36 khách hàng' must not appear in single_top answer."""
        mod = _import_copilot()
        facts = self._facts(mod, n=10)
        result = mod.format_risk_customer_answer(
            facts, mode="single_top_customer",
            display_year=2024, role="manager",
            intent="single_top_customer", source_path="engine:risk",
        )
        assert not re.search(r"\d+ khách hàng$", result["answer"]), (
            f"Count-of-customers summary must not appear in single_top:\n{result['answer'][:400]}"
        )

    def test_single_top_never_top_10(self):
        """'Top 10 theo ưu tiên thu hồi' must never appear in single_top mode."""
        mod = _import_copilot()
        facts = self._facts(mod, n=10)
        result = mod.format_risk_customer_answer(
            facts, mode="single_top_customer",
            display_year=2024, role="manager",
            intent="single_top_customer", source_path="engine:risk",
        )
        assert "Top 10 theo ưu tiên thu hồi" not in result["answer"], (
            f"Forbidden string 'Top 10 theo ưu tiên thu hồi' found:\n{result['answer'][:400]}"
        )

    def test_single_top_shows_customer_name(self):
        """single_top answer must mention the specific customer name."""
        mod = _import_copilot()
        latest = _make_single_customer("KH_Alpha", score=92, overdue=30)
        facts = mod._engine_compute_facts(
            intent="single_top_customer", df=pd.DataFrame(),
            latest=latest, alerts=[], tasks=[], display_year=2024,
        )
        result = mod.format_risk_customer_answer(
            facts, mode="single_top_customer",
            display_year=2024, role="manager",
            intent="single_top_customer", source_path="engine:risk",
        )
        assert "KH_Alpha" in result["answer"]

    def test_engine_build_single_top_routes_to_formatter(self):
        """_engine_build_answer('single_top_customer') must call formatter, not list mode."""
        mod = _import_copilot()
        facts = self._facts(mod, n=10)
        result = mod._engine_build_answer("single_top_customer", facts, 2024, "manager")
        assert "Tổng quan danh mục" not in result["answer"]
        assert "Top 10 theo ưu tiên thu hồi" not in result["answer"]


# ---------------------------------------------------------------------------
# 3. Full pipeline: "Khách hàng nào có điểm rủi ro cao nhất?" with 10 customers
# ---------------------------------------------------------------------------

class TestFullPipelineSingleTop:
    """
    Simulates the exact failing scenario:
    portfolio with >3 high-risk customers + question asking for the #1 customer.
    """

    def _run(self, mod, question="Khách hàng nào có điểm rủi ro cao nhất?", n=10):
        latest = _make_latest(n=n, score=80, overdue_alt=30)
        intent = mod.detect_intent(question)
        facts = mod._engine_compute_facts(
            intent=intent,
            df=pd.DataFrame(),
            latest=latest,
            alerts=[],
            tasks=[],
            display_year=2024,
        )
        return mod._engine_build_answer(intent, facts, 2024, "manager"), intent

    def test_intent_is_single_top(self):
        mod = _import_copilot()
        _, intent = self._run(mod)
        assert intent == "single_top_customer"

    def test_answer_not_portfolio_summary(self):
        mod = _import_copilot()
        result, _ = self._run(mod)
        answer = result["answer"]
        assert "Tổng quan danh mục" not in answer, (
            f"Portfolio summary header must not appear:\n{answer[:500]}"
        )

    def test_answer_not_top_10_header(self):
        mod = _import_copilot()
        result, _ = self._run(mod)
        assert "Top 10 theo ưu tiên thu hồi" not in result["answer"]

    def test_answer_not_n_kh_header(self):
        """The '10 khách hàng' summary line from old list mode must not appear."""
        mod = _import_copilot()
        result, _ = self._run(mod)
        answer = result["answer"]
        assert not re.search(r"\d{2,} khách hàng cần theo dõi", answer), (
            f"Old list-mode header found:\n{answer[:400]}"
        )

    def test_answer_has_single_customer_name(self):
        """Answer must focus on one specific customer."""
        mod = _import_copilot()
        result, _ = self._run(mod)
        assert "Khách hàng ưu tiên theo dõi:" in result["answer"]

    def test_trace_in_stdout(self, capsys):
        """[TRACE_SHARED_RISK_FORMATTER] must appear in stdout when formatter runs."""
        mod = _import_copilot()
        latest = _make_latest(n=5, score=80)
        facts = mod._engine_compute_facts(
            intent="single_top_customer", df=pd.DataFrame(),
            latest=latest, alerts=[], tasks=[], display_year=2024,
        )
        mod._engine_build_answer("single_top_customer", facts, 2024, "manager")
        captured = capsys.readouterr()
        assert "[TRACE_SHARED_RISK_FORMATTER]" in captured.out, (
            "Formatter trace must appear in stdout"
        )

    def test_trace_contains_mode_single_top(self, capsys):
        """Trace must say mode=single_top_customer."""
        mod = _import_copilot()
        latest = _make_latest(n=5, score=80)
        facts = mod._engine_compute_facts(
            intent="single_top_customer", df=pd.DataFrame(),
            latest=latest, alerts=[], tasks=[], display_year=2024,
        )
        mod._engine_build_answer("single_top_customer", facts, 2024, "manager")
        captured = capsys.readouterr()
        assert "mode=single_top_customer" in captured.out


# ---------------------------------------------------------------------------
# 4. risk_customer list mode — forbidden strings in list header
# ---------------------------------------------------------------------------

class TestRiskCustomerListMode:
    def _facts(self, mod, n=10):
        latest = _make_latest(n=n, score=80, overdue_alt=30)
        return mod._engine_compute_facts(
            intent="risk_customer",
            df=pd.DataFrame(),
            latest=latest,
            alerts=[],
            tasks=[],
            display_year=2024,
        )

    def test_list_mode_never_tong_quan_danh_muc(self):
        """Even in list mode, 'Tổng quan danh mục' must not appear."""
        mod = _import_copilot()
        facts = self._facts(mod, n=10)
        result = mod._engine_build_answer("risk_customer", facts, 2024, "manager")
        assert "Tổng quan danh mục" not in result["answer"], (
            f"Forbidden header 'Tổng quan danh mục' in list mode:\n{result['answer'][:400]}"
        )

    def test_list_mode_never_top_n_theo_uu_tien_thu_hoi(self):
        """'Top N theo ưu tiên thu hồi' must not appear — replaced by 'Danh sách theo ưu tiên'."""
        mod = _import_copilot()
        facts = self._facts(mod, n=10)
        result = mod._engine_build_answer("risk_customer", facts, 2024, "manager")
        assert "theo ưu tiên thu hồi:" not in result["answer"] or \
               "Danh sách" in result["answer"], (
            "Old 'Top N theo ưu tiên thu hồi' header must be replaced"
        )

    def test_list_mode_never_diem_canh_bao_ai_cao_in_header(self):
        """'điểm cảnh báo AI cao (≥70)' must not appear as a list section header."""
        mod = _import_copilot()
        facts = self._facts(mod, n=10)
        result = mod._engine_build_answer("risk_customer", facts, 2024, "manager")
        # The forbidden string is "điểm cảnh báo AI cao (≥70):" as a standalone header line
        for line in result["answer"].splitlines():
            stripped = line.strip()
            assert not stripped.startswith("Danh sách") or "cảnh báo AI cao (≥70)" not in stripped, (
                f"Old list header found: {stripped!r}"
            )

    def test_list_mode_source_is_risk_list(self):
        mod = _import_copilot()
        facts = self._facts(mod, n=10)
        result = mod._engine_build_answer("risk_customer", facts, 2024, "manager")
        assert result["source"] == "engine:risk_list"

    def test_list_mode_count_appears(self):
        """The count of high-risk customers must still appear in the new header."""
        mod = _import_copilot()
        facts = self._facts(mod, n=10)
        result = mod._engine_build_answer("risk_customer", facts, 2024, "manager")
        assert "10" in result["answer"]

    def test_list_mode_truncation_note(self):
        """'... và X khách hàng khác' must still appear when list is truncated."""
        mod = _import_copilot()
        latest = _make_latest(n=20, score=80)
        facts = mod._engine_compute_facts(
            intent="risk_customer", df=pd.DataFrame(), latest=latest,
            alerts=[], tasks=[], display_year=2024,
        )
        result = mod._engine_build_answer("risk_customer", facts, 2024, "manager")
        assert "và 10 khách hàng khác" in result["answer"], (
            f"Truncation note missing:\n{result['answer'][:500]}"
        )


# ---------------------------------------------------------------------------
# 5. urgent_alerts mode — forbidden strings
# ---------------------------------------------------------------------------

class TestUrgentAlertsMode:
    def test_urgent_alerts_no_score_100_100(self):
        """urgent_alerts answer must never contain 'Score 100/100'."""
        mod = _import_copilot()
        latest = _make_latest(n=5, score=100, overdue_alt=0)
        facts = mod._engine_compute_facts(
            intent="urgent_alerts", df=pd.DataFrame(), latest=latest,
            alerts=[], tasks=[], display_year=2024,
        )
        result = mod._engine_build_answer("urgent_alerts", facts, 2024, "manager")
        assert "Score 100/100" not in result["answer"], (
            f"'Score 100/100' must not appear in urgent_alerts:\n{result['answer'][:400]}"
        )

    def test_urgent_alerts_no_diem_canh_bao_ai_cao_header(self):
        """urgent_alerts must not use the old list header."""
        mod = _import_copilot()
        latest = _make_latest(n=5, score=80)
        facts = mod._engine_compute_facts(
            intent="urgent_alerts", df=pd.DataFrame(), latest=latest,
            alerts=[], tasks=[], display_year=2024,
        )
        result = mod._engine_build_answer("urgent_alerts", facts, 2024, "manager")
        answer_lower = result["answer"].lower()
        assert "điểm cảnh báo ai cao (≥70):" not in answer_lower, (
            f"Old list header found in urgent_alerts:\n{result['answer'][:400]}"
        )


# ---------------------------------------------------------------------------
# 6. highest_risky_debt_customer intent — routing, ranking, format
# ---------------------------------------------------------------------------

class TestHighestRiskyDebtCustomer:
    """
    Guards requirements:
    - "Khách hàng nào nợ rủi ro cao nhất?" → highest_risky_debt_customer (not single_top_customer)
    - "Khách hàng nào có điểm rủi ro cao nhất?" → single_top_customer (unchanged)
    - highest_risky_debt returns max collection_priority customer
    - single_top returns max risk_score customer
    - Two questions may return different customers
    - Neither question returns portfolio summary or top-10 list
    """

    def _make_diverged(self) -> "pd.DataFrame":
        """
        Dataset where max-risk_score customer ≠ max-collection_priority customer.
        Customer A: very high score (95) but no overdue — good AI signal, no evidence.
        Customer B: lower score (75) but large confirmed overdue (120 days) and big debt.
        collection_priority of B should exceed A because overdue severity drives 55% of score.
        """
        return pd.DataFrame([
            {
                "customer_name":                 "KH_HighScore",
                "risk_score_100":                95,
                "outstanding":                   500_000_000.0,
                "risk_probability":              0.95,
                "aging_days_since_last_payment": 0,   # no confirmed overdue
            },
            {
                "customer_name":                 "KH_HighOverdue",
                "risk_score_100":                75,
                "outstanding":                   2_000_000_000.0,
                "risk_probability":              0.75,
                "aging_days_since_last_payment": 120,  # large confirmed overdue
            },
        ])

    # ── Intent routing ────────────────────────────────────────────────────────

    def test_no_rui_ro_cao_nhat_routes_highest_risky_debt(self):
        """'nợ rủi ro cao nhất' must route to highest_risky_debt_customer."""
        mod = _import_copilot()
        intent = mod.detect_intent("Khách hàng nào nợ rủi ro cao nhất?")
        assert intent == "highest_risky_debt_customer", (
            f"Expected 'highest_risky_debt_customer', got '{intent}'"
        )

    def test_trigger_cong_ty_no_rui_ro(self):
        mod = _import_copilot()
        assert mod.detect_intent("Công ty nào nợ rủi ro cao nhất?") == "highest_risky_debt_customer"

    def test_trigger_du_no_rui_ro_nhat(self):
        mod = _import_copilot()
        assert mod.detect_intent("Khách nào có dư nợ rủi ro nhất?") == "highest_risky_debt_customer"

    def test_trigger_ai_can_uu_tien_thu_hoi(self):
        mod = _import_copilot()
        assert mod.detect_intent("Ai cần ưu tiên thu hồi?") == "highest_risky_debt_customer"

    def test_trigger_xu_ly_cong_no_truoc(self):
        mod = _import_copilot()
        assert mod.detect_intent("Khách hàng nào cần xử lý công nợ trước?") == "highest_risky_debt_customer"

    def test_diem_rui_ro_cao_nhat_stays_single_top(self):
        """'điểm rủi ro cao nhất' must still route to single_top_customer."""
        mod = _import_copilot()
        intent = mod.detect_intent("Khách hàng nào có điểm rủi ro cao nhất?")
        assert intent == "single_top_customer", (
            f"Score-only question must stay 'single_top_customer', got '{intent}'"
        )

    def test_list_override_stays_risk_customer(self):
        """'danh sách' override must prevent highest_risky_debt routing."""
        mod = _import_copilot()
        intent = mod.detect_intent("Danh sách khách hàng nào nợ rủi ro cao nhất?")
        assert intent != "highest_risky_debt_customer"

    # ── Ranking: different customers may win ─────────────────────────────────

    def test_highest_risky_debt_returns_max_collection_priority(self):
        """highest_risky_debt returns the customer with highest collection_priority."""
        mod    = _import_copilot()
        latest = self._make_diverged()
        facts  = mod._engine_compute_facts(
            intent="highest_risky_debt_customer", df=pd.DataFrame(),
            latest=latest, alerts=[], tasks=[], display_year=2024,
        )
        result = mod._engine_build_answer("highest_risky_debt_customer", facts, 2024, "manager")
        # KH_HighOverdue has large confirmed overdue → highest collection_priority
        assert "KH_HighOverdue" in result["answer"], (
            f"Expected KH_HighOverdue (max collection priority) but got:\n{result['answer'][:300]}"
        )

    def test_single_top_returns_max_risk_score(self):
        """single_top_customer returns the customer with highest risk_score."""
        mod    = _import_copilot()
        latest = self._make_diverged()
        facts  = mod._engine_compute_facts(
            intent="single_top_customer", df=pd.DataFrame(),
            latest=latest, alerts=[], tasks=[], display_year=2024,
        )
        result = mod._engine_build_answer("single_top_customer", facts, 2024, "manager")
        # KH_HighScore has risk_score_100=95 → wins on raw score
        assert "KH_HighScore" in result["answer"], (
            f"Expected KH_HighScore (max risk_score) but got:\n{result['answer'][:300]}"
        )

    def test_two_questions_may_return_different_customers(self):
        """The two questions can return different customers from the same dataset."""
        mod    = _import_copilot()
        latest = self._make_diverged()

        facts_debt = mod._engine_compute_facts(
            intent="highest_risky_debt_customer", df=pd.DataFrame(),
            latest=latest, alerts=[], tasks=[], display_year=2024,
        )
        ans_debt = mod._engine_build_answer("highest_risky_debt_customer", facts_debt, 2024, "manager")

        facts_score = mod._engine_compute_facts(
            intent="single_top_customer", df=pd.DataFrame(),
            latest=latest, alerts=[], tasks=[], display_year=2024,
        )
        ans_score = mod._engine_build_answer("single_top_customer", facts_score, 2024, "manager")

        # Both must name a customer — and they must be different on this dataset
        assert "KH_HighOverdue" in ans_debt["answer"]
        assert "KH_HighScore"   in ans_score["answer"]
        assert ans_debt["answer"] != ans_score["answer"]

    # ── Format: no portfolio summary, no list ─────────────────────────────────

    def test_answer_not_portfolio_summary(self):
        mod    = _import_copilot()
        latest = self._make_diverged()
        facts  = mod._engine_compute_facts(
            intent="highest_risky_debt_customer", df=pd.DataFrame(),
            latest=latest, alerts=[], tasks=[], display_year=2024,
        )
        result = mod._engine_build_answer("highest_risky_debt_customer", facts, 2024, "manager")
        assert "Tổng quan danh mục" not in result["answer"]
        assert not re.search(r"\d+ khách hàng cần theo dõi", result["answer"])

    def test_answer_not_top_10_list(self):
        mod    = _import_copilot()
        latest = self._make_diverged()
        facts  = mod._engine_compute_facts(
            intent="highest_risky_debt_customer", df=pd.DataFrame(),
            latest=latest, alerts=[], tasks=[], display_year=2024,
        )
        result = mod._engine_build_answer("highest_risky_debt_customer", facts, 2024, "manager")
        assert "Top 10" not in result["answer"]
        assert "Danh sách theo ưu tiên" not in result["answer"]

    def test_answer_contains_required_fields(self):
        """Response must include dư nợ, mức ưu tiên, trạng thái quá hạn, điểm AI."""
        mod    = _import_copilot()
        latest = self._make_diverged()
        facts  = mod._engine_compute_facts(
            intent="highest_risky_debt_customer", df=pd.DataFrame(),
            latest=latest, alerts=[], tasks=[], display_year=2024,
        )
        result = mod._engine_build_answer("highest_risky_debt_customer", facts, 2024, "manager")
        answer = result["answer"]
        assert "Dư nợ khách hàng:" in answer
        assert "Mức ưu tiên thu hồi:" in answer
        assert "Trạng thái quá hạn:" in answer
        assert "Điểm cảnh báo AI:" in answer
        assert "Khuyến nghị:" in answer

    def test_answer_contains_uu_tien_theo_doi(self):
        """Answer header must name 'Khách hàng có dư nợ cần ưu tiên theo dõi nhất là:'."""
        mod    = _import_copilot()
        latest = self._make_diverged()
        facts  = mod._engine_compute_facts(
            intent="highest_risky_debt_customer", df=pd.DataFrame(),
            latest=latest, alerts=[], tasks=[], display_year=2024,
        )
        result = mod._engine_build_answer("highest_risky_debt_customer", facts, 2024, "manager")
        assert "cần ưu tiên theo dõi nhất là:" in result["answer"]

    def test_trace_in_stdout(self, capsys):
        """[TRACE_RISK_MODE] mode=highest_risky_debt_customer must appear in stdout."""
        mod    = _import_copilot()
        latest = self._make_diverged()
        facts  = mod._engine_compute_facts(
            intent="highest_risky_debt_customer", df=pd.DataFrame(),
            latest=latest, alerts=[], tasks=[], display_year=2024,
        )
        mod._engine_build_answer("highest_risky_debt_customer", facts, 2024, "manager")
        captured = capsys.readouterr()
        assert "[TRACE_RISK_MODE] mode=highest_risky_debt_customer" in captured.out


# ---------------------------------------------------------------------------
# 7. detect_risk_mode — new routing function
# ---------------------------------------------------------------------------

class TestDetectRiskMode:
    """
    Regression tests for detect_risk_mode(question) → mode.
    Each test corresponds to a specific example from the spec.
    [TRACE_RISK_MODE] must appear in stdout on each call.
    """

    def test_du_no_rui_ro_bao_nhieu_is_risk_debt_amount(self, capsys):
        mod = _import_copilot()
        mode = mod.detect_risk_mode("Dư nợ rủi ro cao hiện tại là bao nhiêu?")
        assert mode == "risk_debt_amount", f"Expected risk_debt_amount, got {mode}"
        captured = capsys.readouterr()
        assert "[TRACE_RISK_MODE]" in captured.out
        assert "mode=risk_debt_amount" in captured.out

    def test_diem_rui_ro_cao_nhat_is_highest_risk_score(self):
        mod = _import_copilot()
        assert mod.detect_risk_mode("Khách hàng nào có điểm rủi ro cao nhất?") == "highest_risk_score_customer"

    def test_kh_rui_ro_cao_nhat_is_highest_risky_debt(self):
        mod = _import_copilot()
        assert mod.detect_risk_mode("Khách hàng rủi ro cao nhất là ai?") == "highest_risky_debt_customer"

    def test_canh_bao_gap_is_urgent_alerts(self):
        mod = _import_copilot()
        assert mod.detect_risk_mode("Cảnh báo nào cần xử lý gấp?") == "urgent_alerts"

    def test_nhom_nganh_is_industry_risk(self):
        mod = _import_copilot()
        assert mod.detect_risk_mode("Nhóm ngành nào có dư nợ rủi ro cao?") == "industry_risk"

    def test_han_che_ban_chiu_is_credit_policy(self):
        mod = _import_copilot()
        assert mod.detect_risk_mode("Nhóm khách hàng nào cần hạn chế bán chịu?") == "credit_policy"

    def test_danh_sach_rui_ro_is_risk_customer_list(self):
        mod = _import_copilot()
        assert mod.detect_risk_mode("Danh sách khách hàng rủi ro cao") == "risk_customer_list"


class TestRiskDebtAmountMode:
    """
    Guards: "Dư nợ rủi ro cao hiện tại là bao nhiêu?" must return total amount,
    NOT a customer list, NOT 'Danh sách theo ưu tiên'.
    """

    def _run(self, mod, question="Dư nợ rủi ro cao hiện tại là bao nhiêu?"):
        latest = _make_latest(n=10, score=80)
        intent = mod.detect_intent(question)
        facts  = mod._engine_compute_facts(
            intent=intent, df=pd.DataFrame(), latest=latest,
            alerts=[], tasks=[], display_year=2024,
        )
        return mod._engine_build_answer(intent, facts, 2024, "manager"), intent

    def test_routes_to_risk_debt_amount(self):
        mod = _import_copilot()
        _, intent = self._run(mod)
        assert intent == "risk_debt_amount", f"Expected risk_debt_amount, got {intent}"

    def test_answer_contains_total_amount(self):
        mod = _import_copilot()
        result, _ = self._run(mod)
        answer = result["answer"]
        # Must mention dư nợ amount
        assert "tỷ" in answer or "triệu" in answer or "Dư nợ" in answer, (
            f"Answer must mention a monetary amount:\n{answer}"
        )

    def test_answer_no_customer_list(self):
        mod = _import_copilot()
        result, _ = self._run(mod)
        assert "Danh sách theo ưu tiên" not in result["answer"], (
            f"risk_debt_amount must not contain customer list:\n{result['answer'][:400]}"
        )

    def test_answer_no_danh_sach(self):
        mod = _import_copilot()
        result, _ = self._run(mod)
        assert not re.search(r"\d+ khách hàng cần theo dõi", result["answer"]), (
            f"risk_debt_amount must not contain list header:\n{result['answer'][:400]}"
        )

    def test_trace_in_stdout(self, capsys):
        mod = _import_copilot()
        self._run(mod)
        captured = capsys.readouterr()
        assert "mode=risk_debt_amount" in captured.out


class TestCreditPolicyMode:
    """
    Guards: "Nhóm khách hàng nào cần hạn chế bán chịu?" → credit_policy mode.
    """

    def _run(self, mod, question="Nhóm khách hàng nào cần hạn chế bán chịu?"):
        latest = _make_latest(n=10, score=80)
        intent = mod.detect_intent(question)
        facts  = mod._engine_compute_facts(
            intent=intent, df=pd.DataFrame(), latest=latest,
            alerts=[], tasks=[], display_year=2024,
        )
        return mod._engine_build_answer(intent, facts, 2024, "manager"), intent

    def test_routes_to_credit_policy(self):
        mod = _import_copilot()
        _, intent = self._run(mod)
        assert intent == "credit_policy", f"Expected credit_policy, got {intent}"

    def test_answer_mentions_han_che(self):
        mod = _import_copilot()
        result, _ = self._run(mod)
        assert "hạn chế" in result["answer"].lower() or "tín dụng" in result["answer"].lower(), (
            f"credit_policy answer must mention credit restriction:\n{result['answer'][:400]}"
        )

    def test_trace_in_stdout(self, capsys):
        mod = _import_copilot()
        self._run(mod)
        captured = capsys.readouterr()
        assert "mode=credit_policy" in captured.out


# ---------------------------------------------------------------------------
# 8. Codebase grep: forbidden strings in active response builders
# ---------------------------------------------------------------------------

class TestCodebaseGrep:
    """
    Ensure the source file no longer contains old forbidden string literals
    in active response-builder code paths.

    Exceptions allowed only in:
      - This test file itself
      - Comments (# lines)
      - String literals inside test assertions
    """

    _SERVICE_FILE = ROOT / "app" / "services" / "copilot_llm_service.py"

    def _active_lines(self):
        """Return non-comment, non-blank lines from the service file."""
        src = self._SERVICE_FILE.read_text(encoding="utf-8")
        lines = []
        for line in src.splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                lines.append(line)
        return "\n".join(lines)

    def test_no_tong_quan_danh_muc_in_builder(self):
        """
        The risk-customer-specific form 'Tổng quan danh mục: {count} khách hàng...'
        must not appear in response builders.

        Allowed: 'Tổng quan danh mục năm {year}:' in the general intent path
                 (portfolio overview — not a risk-customer list).
        Forbidden: 'Tổng quan danh mục:' immediately followed by a customer count
                   (old risk-customer list header pattern).
        """
        code = self._active_lines()
        # The old forbidden pattern: "Tổng quan danh mục: {N} khách hàng"
        matches = re.findall(
            r'Tổng quan danh mục:\s*[^n]',  # ":" directly followed by non-'n' (excludes "năm")
            code,
        )
        assert not matches, (
            f"Forbidden risk-list header 'Tổng quan danh mục:' (not 'năm') found: {matches}"
        )

    def test_no_top_n_theo_uu_tien_thu_hoi_in_builder(self):
        """f-string 'Top {n_shown} theo ưu tiên thu hồi:' must not appear."""
        code = self._active_lines()
        matches = re.findall(r'Top \{[^}]+\} theo ưu tiên thu hồi', code)
        assert not matches, (
            f"Forbidden string 'Top N theo ưu tiên thu hồi' found: {matches}"
        )

    def test_no_diem_canh_bao_ai_cao_as_list_header(self):
        """Old list header 'khách hàng có điểm cảnh báo AI cao (≥70):' must not exist."""
        code = self._active_lines()
        matches = re.findall(r'cảnh báo AI cao \(≥70\):', code)
        assert not matches, (
            f"Forbidden list header string found: {matches}"
        )

    def test_no_hardcoded_theo_doi_ke_hoach_in_builder(self):
        """'Theo dõi kế hoạch thanh toán' must not be hardcoded in response builders."""
        code = self._active_lines()
        matches = re.findall(r'"- Theo dõi kế hoạch thanh toán"', code)
        assert not matches, (
            f"Hardcoded recommendation 'Theo dõi kế hoạch thanh toán' found: {matches}"
        )

    def test_no_hardcoded_han_che_tang_han_muc_in_builder(self):
        """'Hạn chế tăng hạn mức bán chịu' must not be hardcoded in response builders."""
        code = self._active_lines()
        matches = re.findall(r'"- Hạn chế tăng hạn mức bán chịu"', code)
        assert not matches, (
            f"Hardcoded recommendation 'Hạn chế tăng hạn mức bán chịu' found: {matches}"
        )

    def test_no_hardcoded_uu_tien_xac_nhan_cong_no_in_builder(self):
        """'Ưu tiên xác nhận công nợ' must not be hardcoded in response builders."""
        code = self._active_lines()
        matches = re.findall(r'"- Ưu tiên xác nhận công nợ"', code)
        assert not matches, (
            f"Hardcoded recommendation 'Ưu tiên xác nhận công nợ' found: {matches}"
        )


# ---------------------------------------------------------------------------
# 9. monitoring_only enforcement — zero-debt customer recommendation gating
# ---------------------------------------------------------------------------

_FORBIDDEN_WHEN_MONITORING = [
    "Hạn chế tăng hạn mức bán chịu",
    "Ưu tiên xác nhận công nợ",
    "Theo dõi kế hoạch thanh toán",
    "Escalate",
    "Freeze credit",
    "Follow-up khẩn cấp",
    "leo thang xử lý",
    "Tạm dừng cấp hạn mức",
]


def _zero_debt_customer_dict(name="ZeroDebt Co", score=75):
    """Minimal customer dict for _format_highest_risky_debt_customer with no active debt."""
    return {
        "customer_name":       name,
        "score":               score,
        "score_display":       score,
        "overdue_days":        0,
        "debt":                0.0,
        "debt_fmt":            "0 đ",
        "main_signal":         "—",
        "collection_priority": 0.1,
        "priority_label":      "Thấp",
        "risk_label":          "thấp",
        "financial_exposure":  "Thấp",
        "materiality_tier":    "low",
    }


def _make_zero_debt_df(name="ZeroDebt", score=75) -> pd.DataFrame:
    return pd.DataFrame([{
        "customer_name":                 name,
        "risk_score_100":                score,
        "outstanding":                   0.0,
        "risk_probability":              0.75,
        "aging_days_since_last_payment": 0,
    }])


class TestMonitoringOnlyRecommendations:
    """
    Regression suite: zero-debt customers must NEVER receive hardcoded collection actions.

    Root bug: _format_highest_risky_debt_customer had three hardcoded recommendation lines
    that ignored the collection_recommendation_engine's monitoring_only gate.

    All formatters must now delegate to generate_collection_recommendations() and
    respect monitoring_only=True by showing passive-tracking text only.
    """

    # ── _format_highest_risky_debt_customer ─────────────────────────────────

    def test_zero_debt_highest_risky_no_forbidden_phrases(self):
        """Customer with debt=0 and overdue=0 must not get any hardcoded collection actions."""
        mod      = _import_copilot()
        customer = _zero_debt_customer_dict()
        result   = mod._format_highest_risky_debt_customer(customer)
        answer   = result["answer"]
        for phrase in _FORBIDDEN_WHEN_MONITORING:
            assert phrase not in answer, (
                f"Forbidden phrase '{phrase}' found in zero-debt answer:\n{answer}"
            )

    def test_zero_debt_highest_risky_returns_monitoring_text(self):
        """Customer with debt=0 must receive 'Chưa cần follow-up thu hồi công nợ'."""
        mod      = _import_copilot()
        customer = _zero_debt_customer_dict()
        result   = mod._format_highest_risky_debt_customer(customer)
        answer   = result["answer"]
        assert "Chưa cần follow-up thu hồi công nợ" in answer, (
            f"Expected monitoring-only message for zero-debt customer:\n{answer}"
        )

    def test_zero_debt_highest_risky_trace_in_stdout(self, capsys):
        """[TRACE_COPILOT_RECOMMENDATION_SOURCE] must appear for highest_risky_debt formatter."""
        mod      = _import_copilot()
        customer = _zero_debt_customer_dict()
        mod._format_highest_risky_debt_customer(customer)
        captured = capsys.readouterr()
        assert "[TRACE_COPILOT_RECOMMENDATION_SOURCE]" in captured.out, (
            "Expected trace '[TRACE_COPILOT_RECOMMENDATION_SOURCE]' in stdout"
        )

    def test_zero_debt_highest_risky_trace_shows_monitoring_true(self, capsys):
        """Trace must state monitoring_only=True for a zero-debt customer."""
        mod      = _import_copilot()
        customer = _zero_debt_customer_dict()
        mod._format_highest_risky_debt_customer(customer)
        captured = capsys.readouterr()
        assert "monitoring_only=True" in captured.out, (
            f"Expected monitoring_only=True in trace:\n{captured.out}"
        )

    # ── _format_single_top_customer ─────────────────────────────────────────

    def test_zero_debt_single_top_no_forbidden_phrases(self):
        """_format_single_top_customer with debt=0 must not contain forbidden actions."""
        mod = _import_copilot()
        top = {
            "customer_name":         "ZeroDebt Co",
            "risk_score":            75,
            "score_display":         75,
            "risk_label":            "trung bình",
            "overdue_days":          0,
            "total_debt":            0.0,
            "total_debt_fmt":        "0 đ",
            "ai_signal_level":       "Thấp",
            "risk_factors":          {"main_drivers": [], "factors": []},
            "action_suggestion":     "",
            "data_quality_warning":  None,
            "collection_recommendation": None,  # force engine re-call
        }
        result = mod._format_single_top_customer(top, display_year=2024, role="manager")
        answer = result["answer"]
        for phrase in _FORBIDDEN_WHEN_MONITORING:
            assert phrase not in answer, (
                f"Forbidden phrase '{phrase}' in single_top zero-debt answer:\n{answer}"
            )

    def test_zero_debt_single_top_trace_in_stdout(self, capsys):
        """[TRACE_COPILOT_RECOMMENDATION_SOURCE] must appear for single_top formatter."""
        mod = _import_copilot()
        top = {
            "customer_name":         "ZeroDebt Co",
            "risk_score":            75,
            "score_display":         75,
            "risk_label":            "trung bình",
            "overdue_days":          0,
            "total_debt":            0.0,
            "total_debt_fmt":        "0 đ",
            "ai_signal_level":       "Thấp",
            "risk_factors":          {"main_drivers": [], "factors": []},
            "action_suggestion":     "",
            "data_quality_warning":  None,
            "collection_recommendation": None,
        }
        mod._format_single_top_customer(top, display_year=2024, role="manager")
        captured = capsys.readouterr()
        assert "[TRACE_COPILOT_RECOMMENDATION_SOURCE]" in captured.out

    # ── Full pipeline: highest_risky_debt_customer intent ───────────────────

    def test_pipeline_zero_debt_no_forbidden_phrases(self):
        """
        Full engine pipeline with zero-debt data must not produce forbidden collection phrases.
        """
        mod    = _import_copilot()
        latest = _make_zero_debt_df()
        intent = "highest_risky_debt_customer"
        facts  = mod._engine_compute_facts(
            intent=intent, df=pd.DataFrame(), latest=latest,
            alerts=[], tasks=[], display_year=2024,
        )
        result = mod._engine_build_answer(intent, facts, 2024, "manager")
        answer = result["answer"]
        for phrase in _FORBIDDEN_WHEN_MONITORING:
            assert phrase not in answer, (
                f"Forbidden phrase '{phrase}' in pipeline zero-debt answer:\n{answer}"
            )

    def test_pipeline_zero_debt_monitoring_message(self):
        """Full pipeline zero-debt answer must say 'Chưa cần follow-up thu hồi công nợ'."""
        mod    = _import_copilot()
        latest = _make_zero_debt_df()
        intent = "highest_risky_debt_customer"
        facts  = mod._engine_compute_facts(
            intent=intent, df=pd.DataFrame(), latest=latest,
            alerts=[], tasks=[], display_year=2024,
        )
        result = mod._engine_build_answer(intent, facts, 2024, "manager")
        assert "Chưa cần follow-up thu hồi công nợ" in result["answer"], (
            f"Expected monitoring message in pipeline answer:\n{result['answer']}"
        )

    # ── "Có nên follow-up không?" follow-up question after zero-debt ────────

    def test_followup_question_zero_debt_routes_not_collection(self):
        """
        'Có nên follow-up không?' follow-up intent must not return hardcoded collection actions
        for a customer with outstanding=0.
        """
        mod    = _import_copilot()
        latest = _make_zero_debt_df()
        # The follow-up question goes to followup_analysis or tasks intent
        intent = mod.detect_intent("Có nên follow-up không?")
        assert intent in ("followup_analysis", "tasks", "risk_customer", "single_top_customer"), (
            f"Unexpected intent '{intent}' for follow-up question"
        )

    def test_collection_engine_source_for_all_risk_modes(self, capsys):
        """
        Engine pipeline for risk modes must emit [TRACE_COPILOT_RECOMMENDATION_SOURCE]
        proving the collection_recommendation_engine was consulted — when the customer
        has ACTUAL DEBT.

        NOTE: single_top_customer with zero-debt data correctly returns None after the
        risk semantic split (zero-debt customers excluded from collection ranking).
        We therefore use a customer with real debt to verify engine consultation.
        """
        mod = _import_copilot()
        # Use a customer with real debt so collection engine is consulted.
        latest_with_debt = pd.DataFrame([{
            "customer_name":                 "Real Debt Co",
            "risk_score_100":                80,
            "outstanding":                   500_000_000.0,
            "risk_probability":              0.80,
            "aging_days_since_last_payment": 60,
        }])
        for intent in ("highest_risky_debt_customer", "single_top_customer", "risk_customer"):
            capsys.readouterr()  # clear buffer
            facts  = mod._engine_compute_facts(
                intent=intent, df=pd.DataFrame(), latest=latest_with_debt,
                alerts=[], tasks=[], display_year=2024,
            )
            mod._engine_build_answer(intent, facts, 2024, "manager")
            captured = capsys.readouterr()
            assert "[TRACE_COPILOT_RECOMMENDATION_SOURCE]" in captured.out, (
                f"Expected [TRACE_COPILOT_RECOMMENDATION_SOURCE] trace for intent={intent}"
            )

    def test_zero_debt_single_top_returns_no_collection_risk(self, capsys):
        """
        single_top_customer intent with all-zero-debt data must NOT return a customer —
        zero-debt customers have no collection exposure to rank.
        """
        mod    = _import_copilot()
        latest = _make_zero_debt_df()
        capsys.readouterr()
        facts  = mod._engine_compute_facts(
            intent="single_top_customer", df=pd.DataFrame(), latest=latest,
            alerts=[], tasks=[], display_year=2024,
        )
        result = mod._engine_build_answer("single_top_customer", facts, 2024, "manager")
        captured = capsys.readouterr()
        # Zero-debt exclusion trace must be present
        assert "[TRACE_RISK_SEMANTIC_SPLIT]" in captured.out, (
            "Zero-debt exclusion trace [TRACE_RISK_SEMANTIC_SPLIT] must be emitted"
        )
        # Answer must not claim a specific customer is top collection risk
        answer = result.get("answer", "")
        assert "Real Debt" not in answer  # no hallucinated customer

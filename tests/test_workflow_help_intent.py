"""
tests/test_workflow_help_intent.py

Regression tests for workflow_help intent priority fix.

Root cause: detect_intent() checked domain keywords (risk_customer,
revenue_forecast, receivable_analysis, followup_analysis) before
workflow_help semantics, so HOW-TO questions with topic keywords were
mis-routed to business intents.

Fix: is_workflow_help_question() requires BOTH a help/action keyword AND
a workflow topic keyword, and is checked BEFORE domain intents in
detect_intent() (step 2.6, right after early_warning_30d).
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _import_copilot():
    try:
        import importlib
        return importlib.import_module("app.services.copilot_llm_service")
    except Exception as exc:
        pytest.skip(f"copilot_llm_service not importable: {exc}")


# ── workflow_help MUST fire for HOW-TO questions ──────────────────────────────

_WORKFLOW_HELP_CASES = [
    # Spec-required cases
    "Tôi muốn xem khách hàng rủi ro thì làm thế nào?",
    "Làm sao để export báo cáo?",
    # Additional HOW-TO + topic combos
    "Làm sao để xuất báo cáo công nợ?",
    "Cách xem forecast doanh thu?",
    "Cách tạo follow-up?",
    "Hướng dẫn xem báo cáo quá hạn",
    "Thao tác xuất báo cáo như thế nào?",
    "Xem ở đâu để thấy khách hàng rủi ro?",
    # Note: "Làm thế nào để sử dụng tính năng early warning?" intentionally
    # routes to early_warning_30d (checked before workflow_help) — correct behaviour.
]


@pytest.mark.parametrize("question", _WORKFLOW_HELP_CASES)
def test_howto_routes_to_workflow_help(question):
    mod = _import_copilot()
    intent = mod.detect_intent(question)
    assert intent == "workflow_help", (
        f"Expected workflow_help for HOW-TO question {question!r}, got {intent!r}"
    )


# ── Business questions MUST NOT route to workflow_help ───────────────────────

_BUSINESS_CASES = [
    ("Khách hàng nào rủi ro cao nhất?",        "single_top_customer"),
    ("Khách hàng nào có điểm rủi ro cao nhất?", "single_top_customer"),
    ("Doanh thu tháng tới bao nhiêu?",          "revenue_forecast"),
    ("Dư nợ hiện tại là bao nhiêu?",            "receivable_analysis"),
    ("Công nợ quá hạn hiện tại?",               "receivable_analysis"),
    ("Nhóm ngành nào có dư nợ rủi ro cao?",     "industry_risk"),
    ("Cảnh báo nào cần xử lý gấp?",            "urgent_alerts"),
]


@pytest.mark.parametrize("question,expected_intent", _BUSINESS_CASES)
def test_business_question_not_workflow_help(question, expected_intent):
    mod = _import_copilot()
    intent = mod.detect_intent(question)
    assert intent != "workflow_help", (
        f"Business question {question!r} must NOT route to workflow_help"
    )
    assert intent == expected_intent, (
        f"Business question {question!r}: expected {expected_intent!r}, got {intent!r}"
    )


# ── is_workflow_help_question() unit tests ────────────────────────────────────

class TestIsWorkflowHelpQuestion:
    def test_returns_true_for_howto_with_topic(self):
        mod = _import_copilot()
        assert mod.is_workflow_help_question("Làm thế nào để xem khách hàng rủi ro?") is True

    def test_returns_false_when_no_help_keyword(self):
        mod = _import_copilot()
        assert mod.is_workflow_help_question("Khách hàng nào rủi ro cao nhất?") is False

    def test_returns_false_when_no_topic_keyword(self):
        mod = _import_copilot()
        # "Làm thế nào" without any known topic
        assert mod.is_workflow_help_question("Làm thế nào để nấu phở?") is False

    def test_returns_false_for_pure_revenue_question(self):
        mod = _import_copilot()
        assert mod.is_workflow_help_question("Doanh thu tháng tới là bao nhiêu?") is False

    def test_returns_false_for_pure_receivable_question(self):
        mod = _import_copilot()
        assert mod.is_workflow_help_question("Dư nợ hiện tại là bao nhiêu?") is False


# ── Trace logging ─────────────────────────────────────────────────────────────

class TestWorkflowHelpTrace:
    def test_trace_printed_for_workflow_help(self, capsys):
        mod = _import_copilot()
        mod.is_workflow_help_question("Tôi muốn xem khách hàng rủi ro thì làm thế nào?")
        captured = capsys.readouterr()
        assert "TRACE_WORKFLOW_HELP_DETECTION" in captured.out, (
            "is_workflow_help_question must print [TRACE_WORKFLOW_HELP_DETECTION]"
        )

    def test_trace_contains_expected_fields(self, capsys):
        mod = _import_copilot()
        mod.is_workflow_help_question("Làm sao để xuất báo cáo?")
        captured = capsys.readouterr()
        assert "matched_help_keyword=" in captured.out
        assert "matched_topic=" in captured.out
        assert "decision=workflow_help" in captured.out

    def test_no_trace_for_non_workflow_question(self, capsys):
        mod = _import_copilot()
        mod.is_workflow_help_question("Doanh thu tháng tới là bao nhiêu?")
        captured = capsys.readouterr()
        assert "TRACE_WORKFLOW_HELP_DETECTION" not in captured.out


# ── Generic onboarding regression ────────────────────────────────────────────
# These questions have NO business topic keyword but MUST route to workflow_help.

_GENERIC_ONBOARDING_CASES = [
    "hướng dẫn sử dụng hệ thống",
    "làm sao để sử dụng hệ thống này",
    "bắt đầu từ đâu?",
    "how to use the system?",
    "hệ thống này dùng để làm gì?",
    "tính năng gì trong hệ thống này",
    "help me use this system",
    "get started",
]


@pytest.mark.parametrize("question", _GENERIC_ONBOARDING_CASES)
def test_generic_onboarding_routes_to_workflow_help(question):
    """Generic system-help questions must map to workflow_help (path A)."""
    mod = _import_copilot()
    intent = mod.detect_intent(question)
    assert intent == "workflow_help", (
        f"Generic onboarding question {question!r} expected workflow_help, got {intent!r}"
    )


@pytest.mark.parametrize("question", _GENERIC_ONBOARDING_CASES)
def test_generic_onboarding_is_workflow_help_unit(question):
    """is_workflow_help_question() must return True for generic onboarding phrases."""
    mod = _import_copilot()
    assert mod.is_workflow_help_question(question) is True, (
        f"is_workflow_help_question({question!r}) must be True"
    )


class TestGenericWorkflowHelpTrace:
    def test_trace_workflow_help_generic_printed(self, capsys):
        mod = _import_copilot()
        mod.is_workflow_help_question("hướng dẫn sử dụng hệ thống")
        captured = capsys.readouterr()
        assert "TRACE_WORKFLOW_HELP_GENERIC" in captured.out, (
            "Generic onboarding path must print [TRACE_WORKFLOW_HELP_GENERIC]"
        )

    def test_generic_trace_contains_matched_keyword(self, capsys):
        mod = _import_copilot()
        mod.is_workflow_help_question("bắt đầu từ đâu?")
        captured = capsys.readouterr()
        assert "matched_generic_keyword=" in captured.out
        assert "decision=workflow_help" in captured.out


# ── Business analytical questions still MUST NOT become workflow_help ─────────

@pytest.mark.parametrize("question,expected", [
    ("khách hàng nào rủi ro cao nhất?", "single_top_customer"),
    ("doanh thu tháng tới bao nhiêu?",  "revenue_forecast"),
])
def test_business_questions_not_affected_by_generic_keywords(question, expected):
    """Confirm business routing protections still hold after generic keyword addition."""
    mod = _import_copilot()
    intent = mod.detect_intent(question)
    assert intent == expected, (
        f"Business question {question!r}: expected {expected!r}, got {intent!r}"
    )

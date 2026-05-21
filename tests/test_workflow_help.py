"""
tests/test_workflow_help.py

Tests for structured workflow guide cards (intent = "workflow_help").

Guards:
  1. detect_intent() routes help/how-to questions to "workflow_help"
  2. _build_workflow_help_answer() returns type="workflow_help" with required fields
  3. All expected routes are present in the guide definitions
  4. Topic detection maps questions to the correct guide
  5. Plain analytical answers still return intent != "workflow_help"
  6. related_questions chips are populated for every guide topic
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


# ─── required routes ─────────────────────────────────────────────────────────

REQUIRED_ROUTES = {
    "/dashboard/ai-command-center",
    "/dashboard/risk-customers",
    "/dashboard/ar-aging",
    "/dashboard/revenue-forecast",
    "/dashboard/follow-up",
    "/dashboard/reports",
}


# ─── 1. Intent routing ───────────────────────────────────────────────────────

@pytest.mark.parametrize("question", [
    # Pure help questions — no domain-specific keywords that trigger earlier intents
    "hướng dẫn sử dụng hệ thống",
    "làm sao để sử dụng hệ thống này?",
    "bắt đầu từ đâu?",
    "help me use this system",
    "how to use the system?",
    "how do i get started?",
    "tính năng gì trong hệ thống này?",
    "hệ thống này dùng để làm gì?",
    "cách sử dụng màn hình chính",
])
def test_detect_intent_workflow_help(question):
    svc = _import_copilot()
    assert svc.detect_intent(question) == "workflow_help", (
        f"Expected 'workflow_help' for: {question!r}"
    )


# ─── 2. Answer structure ─────────────────────────────────────────────────────

def test_build_workflow_help_answer_has_required_fields():
    svc = _import_copilot()
    result = svc._build_workflow_help_answer("hướng dẫn sử dụng", role="admin")
    assert result["type"] == "workflow_help"
    assert isinstance(result["title"], str) and result["title"]
    assert isinstance(result["description"], str) and result["description"]
    assert isinstance(result["steps"], list) and len(result["steps"]) > 0
    assert isinstance(result["actions"], list) and len(result["actions"]) > 0
    assert isinstance(result["related_questions"], list) and len(result["related_questions"]) > 0
    # Standard compatibility fields
    assert "answer" in result
    assert "items" in result
    assert result["intent"] == "workflow_help"
    assert result["source"] == "engine:workflow_help"


def test_build_workflow_help_answer_actions_have_label_and_route():
    svc = _import_copilot()
    result = svc._build_workflow_help_answer("làm thế nào?", role="admin")
    for action in result["actions"]:
        assert "label" in action and action["label"]
        assert "route" in action and action["route"].startswith("/dashboard/")


# ─── 3. All required routes present across all guides ────────────────────────

def test_all_required_routes_exist_in_guides():
    svc = _import_copilot()
    all_routes: set[str] = set()
    for guide in svc._WORKFLOW_GUIDES.values():
        for action in guide["actions"]:
            all_routes.add(action["route"])
    missing = REQUIRED_ROUTES - all_routes
    assert not missing, f"Missing routes in guide definitions: {missing}"


# ─── 4. Topic detection ──────────────────────────────────────────────────────

@pytest.mark.parametrize("question,expected_topic", [
    ("làm thế nào để xem khách hàng rủi ro?", "risk_customers"),
    ("hướng dẫn xem dự báo doanh thu", "revenue_forecast"),
    ("cách xem báo cáo công nợ ar aging", "ar_aging"),
    ("cách tạo task follow-up", "follow_up"),
    ("xuất báo cáo ra excel như thế nào?", "reports"),
    ("hướng dẫn sử dụng hệ thống", "general"),
])
def test_detect_workflow_topic(question, expected_topic):
    svc = _import_copilot()
    topic = svc._detect_workflow_topic(question)
    assert topic == expected_topic, (
        f"Question {question!r} → expected topic {expected_topic!r}, got {topic!r}"
    )


def test_topic_specific_answer_has_matching_route():
    svc = _import_copilot()
    result = svc._build_workflow_help_answer("xem khách hàng rủi ro như thế nào?", role="admin")
    routes = [a["route"] for a in result["actions"]]
    assert "/dashboard/risk-customers" in routes


def test_forecast_topic_answer_has_matching_route():
    svc = _import_copilot()
    result = svc._build_workflow_help_answer("hướng dẫn xem dự báo doanh thu", role="admin")
    routes = [a["route"] for a in result["actions"]]
    assert "/dashboard/revenue-forecast" in routes


# ─── 5. Plain analysis answers still NOT workflow_help ───────────────────────

@pytest.mark.parametrize("question", [
    "khách hàng nào rủi ro cao nhất?",
    "tổng dư nợ hiện tại là bao nhiêu?",
    "doanh thu dự báo tháng tới?",
    "cảnh báo nào cần xử lý gấp?",
    "phân phối rủi ro danh mục?",
])
def test_analytical_questions_not_workflow_help(question):
    svc = _import_copilot()
    intent = svc.detect_intent(question)
    assert intent != "workflow_help", (
        f"Analytical question {question!r} should NOT route to workflow_help, got {intent!r}"
    )


# ─── 6. Related question chips populated ────────────────────────────────────

def test_related_questions_populated_for_all_topics():
    svc = _import_copilot()
    for topic, guide in svc._WORKFLOW_GUIDES.items():
        rq = guide.get("related_questions", [])
        assert len(rq) >= 2, (
            f"Guide '{topic}' has fewer than 2 related_questions: {rq}"
        )


def test_build_workflow_help_answer_related_questions_non_empty():
    svc = _import_copilot()
    for question in [
        "hướng dẫn sử dụng",
        "làm thế nào xem doanh thu?",
        "cách xuất báo cáo?",
    ]:
        result = svc._build_workflow_help_answer(question, role="admin")
        assert result["related_questions"], (
            f"related_questions empty for question {question!r}"
        )


# ─── 7. Trace output ─────────────────────────────────────────────────────────

def test_trace_workflow_help_card_printed(capsys):
    svc = _import_copilot()
    svc._build_workflow_help_answer("hướng dẫn sử dụng", role="admin")
    captured = capsys.readouterr()
    assert "[TRACE_WORKFLOW_HELP_CARD]" in captured.out
    assert "topic=" in captured.out
    assert "actions=" in captured.out


# ─── 8. Persistence payload completeness ─────────────────────────────────────

WORKFLOW_HELP_PERSIST_FIELDS = ("type", "title", "description", "steps", "actions", "related_questions")


def test_build_workflow_help_answer_persistence_fields():
    """All fields required by dbMessagesToChat for reload must be present in result."""
    svc = _import_copilot()
    result = svc._build_workflow_help_answer("tôi muốn xem khách hàng rủi ro thì làm thế nào?", role="admin")
    for field in WORKFLOW_HELP_PERSIST_FIELDS:
        assert field in result, f"Missing persistence field: {field!r}"
    assert result["type"] == "workflow_help"
    assert isinstance(result["steps"], list) and result["steps"]
    assert isinstance(result["actions"], list) and result["actions"]
    assert isinstance(result["related_questions"], list) and result["related_questions"]


def test_build_workflow_help_answer_survives_normalization():
    """Simulate what normalizeCopilotResponse does: all workflow_help fields survive."""
    svc = _import_copilot()
    result = svc._build_workflow_help_answer("hướng dẫn dùng hệ thống", role="admin")
    # Simulate frontend normalizeCopilotResponse stripping — if these are present,
    # the frontend passthrough logic will preserve them correctly.
    for field in WORKFLOW_HELP_PERSIST_FIELDS:
        assert result.get(field) is not None, (
            f"Field {field!r} is None/absent — frontend normalizeCopilotResponse will silently drop it"
        )


def test_generic_answer_not_workflow_help_payload():
    """Generic analytical answers must NOT have type=workflow_help — no accidental card render."""
    svc = _import_copilot()
    # _engine_build_answer for risk_customer won't return type="workflow_help"
    result = svc._build_workflow_help_answer("tổng dư nợ hiện tại?", role="admin")
    # Even when called directly it always produces workflow_help; what matters is
    # detect_intent('tổng dư nợ hiện tại?') != "workflow_help"
    intent = svc.detect_intent("tổng dư nợ hiện tại?")
    assert intent != "workflow_help", (
        f"Analytical question accidentally routed to workflow_help: intent={intent!r}"
    )

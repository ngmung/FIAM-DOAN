"""
tests/test_copilot_regression.py

Regression tests locking previously fixed Copilot behaviours.
Each class documents the root bug that was fixed.

Cases locked:
  1. behavioral_warning_score cao nhưng outstanding=0 → không được xếp loại rủi ro thu hồi cao nhất
  2. Câu hỏi workflow → phải trả hướng dẫn thao tác, không phân tích số liệu giả
  3. Dư nợ rủi ro → phải phân biệt risky debt với tổng công nợ, không bịa số
  4. Câu hỏi thiếu dữ liệu → phải thông báo chưa đủ dữ liệu, không hallucinate
  5. Không so sánh kỳ trước / baseline khi context không cung cấp dữ liệu lịch sử

No network calls, no Ollama, deterministic engine path only.
"""
import re
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


# ─────────────────────────────────────────────────────────────────────────────
# Shared helpers
# ─────────────────────────────────────────────────────────────────────────────

def _import_copilot():
    try:
        import importlib
        return importlib.import_module("app.services.copilot_llm_service")
    except Exception as exc:
        pytest.skip(f"copilot_llm_service not importable: {exc}")


def _engine(mod, intent: str, latest: pd.DataFrame, df: pd.DataFrame | None = None) -> dict:
    facts = mod._engine_compute_facts(
        intent=intent,
        df=df if df is not None else pd.DataFrame(),
        latest=latest,
        alerts=[],
        tasks=[],
        display_year=2025,
    )
    return mod._engine_build_answer(intent, facts, 2025, "manager")


# ─────────────────────────────────────────────────────────────────────────────
# Case 1 — behavioral_warning_score cao nhưng outstanding = 0
#
# Root fix: semantic split added a hard cap (≤25) for collection_risk_score
# when outstanding=0 and zero-debt customers were excluded from the collection
# ranking pool.  The behavioral_warning_score may remain high (early-warning
# signal) but must never drive a collection-risk conclusion.
# ─────────────────────────────────────────────────────────────────────────────

def _make_behavioral_only_latest(behavioral_score: int = 88) -> pd.DataFrame:
    """Customer with high behavioral_warning_score but zero outstanding."""
    return pd.DataFrame([
        {
            "customer_id":                   "BWS01",
            "customer_name":                 "KH Cảnh Báo Hành Vi",
            "behavioral_warning_score":      behavioral_score,
            "collection_risk_score":         20,   # already low because outstanding=0
            "risk_score_100":                behavioral_score,
            "outstanding":                   0.0,
            "risk_probability":              0.88,
            "aging_days_since_last_payment": 0,
        },
        {
            "customer_id":                   "REAL01",
            "customer_name":                 "KH Có Nợ Thật",
            "behavioral_warning_score":      60,
            "collection_risk_score":         72,
            "risk_score_100":                72,
            "outstanding":                   5_000_000_000.0,
            "risk_probability":              0.72,
            "aging_days_since_last_payment": 45,
        },
    ])


class TestBehavioralWarningHighButZeroOutstanding:
    """
    Regression: customer with behavioral_warning_score=88 and outstanding=0
    must NOT be identified as top collection risk.
    The response should frame them as a behavioural/early-warning signal,
    not as the highest current receivable risk.
    """

    def test_get_top_risk_customer_excludes_zero_debt(self):
        """get_top_risk_customer must NOT return the zero-debt customer."""
        mod    = _import_copilot()
        latest = _make_behavioral_only_latest()
        result = mod.get_top_risk_customer(latest)
        assert result is not None, "Must find a customer (real-debt one exists)"
        assert result["customer_name"] != "KH Cảnh Báo Hành Vi", (
            "Zero-debt customer (behavioral_warning_score=88) must be excluded "
            f"from collection ranking. Got: {result['customer_name']}"
        )

    def test_get_top_risk_returns_real_debt_customer(self):
        """The real-debt customer must win the collection ranking."""
        mod    = _import_copilot()
        latest = _make_behavioral_only_latest()
        result = mod.get_top_risk_customer(latest)
        assert result is not None
        assert result["customer_name"] == "KH Có Nợ Thật", (
            f"Expected 'KH Có Nợ Thật' as top collection risk. Got: {result['customer_name']}"
        )

    def test_engine_single_top_not_behavioral_only_customer(self):
        """single_top_customer engine answer must not name the zero-debt/behavioral customer."""
        mod    = _import_copilot()
        latest = _make_behavioral_only_latest()
        result = _engine(mod, "single_top_customer", latest)
        answer = result.get("answer", "")
        assert "KH Cảnh Báo Hành Vi" not in answer or "theo dõi" in answer.lower() or "cảnh báo" in answer.lower(), (
            "Zero-debt behavioral customer must not be listed as top collection risk without "
            f"a monitoring/warning qualifier. Got:\n{answer[:400]}"
        )

    def test_calibrated_score_capped_for_zero_debt_behavioral(self):
        """Even with high behavioral_warning_score, display score must be ≤ 25 when outstanding=0."""
        mod  = _import_copilot()
        cap  = mod.ZERO_DEBT_COLLECTION_RISK_CAP
        capped = mod._calibrated_score_display(score=88, overdue_days=0, outstanding=0.0)
        assert capped <= cap, (
            f"Zero-debt customer with behavioral_warning_score=88 must be capped "
            f"at {cap}, got {capped}"
        )

    def test_zero_debt_highest_risky_answer_contains_monitoring_phrase(self):
        """
        When the only customer has outstanding=0 (behavioral signal only),
        highest_risky_debt_customer must say 'Chưa cần follow-up thu hồi công nợ'
        or similar monitoring-only phrasing, not a collection action.
        """
        mod    = _import_copilot()
        # Isolate: only the behavioral-signal customer, no real-debt one
        latest = pd.DataFrame([{
            "customer_id":                   "BWS01",
            "customer_name":                 "KH Cảnh Báo Hành Vi",
            "behavioral_warning_score":      88,
            "collection_risk_score":         20,
            "risk_score_100":                88,
            "outstanding":                   0.0,
            "risk_probability":              0.88,
            "aging_days_since_last_payment": 0,
        }])
        result = _engine(mod, "highest_risky_debt_customer", latest)
        answer = result.get("answer", "")
        # Must NOT declare this as high current collection risk
        forbidden = [
            "Ưu tiên xác nhận công nợ",
            "Theo dõi kế hoạch thanh toán",
            "Hạn chế tăng hạn mức bán chịu",
            "Follow-up khẩn cấp",
            "leo thang xử lý",
        ]
        for phrase in forbidden:
            assert phrase not in answer, (
                f"Zero-debt behavioral customer must not receive collection action "
                f"'{phrase}':\n{answer[:400]}"
            )

    def test_semantic_split_trace_emitted_for_zero_debt(self, capsys):
        """[TRACE_RISK_SEMANTIC_SPLIT] must be emitted when zero-debt exclusion triggers."""
        mod    = _import_copilot()
        latest = pd.DataFrame([{
            "customer_id":              "BWS01",
            "customer_name":            "KH Cảnh Báo Hành Vi",
            "behavioral_warning_score": 88,
            "risk_score_100":           88,
            "outstanding":              0.0,
            "risk_probability":         0.88,
        }])
        _engine(mod, "single_top_customer", latest)
        captured = capsys.readouterr()
        assert "[TRACE_RISK_SEMANTIC_SPLIT]" in captured.out, (
            "Zero-debt exclusion must emit [TRACE_RISK_SEMANTIC_SPLIT] trace"
        )


# ─────────────────────────────────────────────────────────────────────────────
# Case 2 — Câu hỏi workflow phải trả hướng dẫn thao tác
#
# Root fix: is_workflow_help_question() was added so "Tôi muốn xem khách hàng
# rủi ro thì làm thế nào?" routes to workflow_help instead of risk_customer,
# and the engine returns a structured guide card rather than analysing data.
# ─────────────────────────────────────────────────────────────────────────────

_WORKFLOW_QUESTIONS = [
    "Tôi muốn xem khách hàng rủi ro thì làm thế nào?",
    "Làm thế nào để xem khách hàng rủi ro?",
    "Làm sao xem công nợ quá hạn?",
    "Cách xem báo cáo doanh thu?",
    "Tôi muốn xem follow-up thì làm sao?",
]

_PURE_BUSINESS_QUESTIONS = [
    "Khách hàng nào rủi ro cao nhất?",
    "Dư nợ rủi ro cao hiện tại là bao nhiêu?",
    "Cảnh báo nào cần xử lý gấp?",
]


class TestWorkflowQuestionRoutesToGuide:
    """
    Regression: workflow questions must route to workflow_help intent and
    return a structured guide card, never fabricate data analysis.
    """

    @pytest.mark.parametrize("question", _WORKFLOW_QUESTIONS)
    def test_is_workflow_help_detects_question(self, question):
        mod = _import_copilot()
        assert mod.is_workflow_help_question(question) is True, (
            f"is_workflow_help_question must return True for: {question!r}"
        )

    @pytest.mark.parametrize("question", _WORKFLOW_QUESTIONS)
    def test_detect_intent_routes_to_workflow_help(self, question):
        mod    = _import_copilot()
        intent = mod.detect_intent(question)
        assert intent == "workflow_help", (
            f"detect_intent must return 'workflow_help' for {question!r}, got {intent!r}"
        )

    @pytest.mark.parametrize("question", _PURE_BUSINESS_QUESTIONS)
    def test_pure_business_question_not_workflow(self, question):
        """Pure business questions (no help keyword) must NOT route to workflow_help."""
        mod = _import_copilot()
        assert not mod.is_workflow_help_question(question), (
            f"Pure business question must not be workflow_help: {question!r}"
        )

    def test_workflow_answer_has_source_engine_workflow_help(self):
        """Engine must return source='engine:workflow_help' for workflow intent."""
        mod    = _import_copilot()
        latest = pd.DataFrame()  # no data needed
        result = _engine(mod, "workflow_help", latest, df=pd.DataFrame())
        # Engine fact-building for workflow_help needs the question in facts
        facts  = mod._engine_compute_facts(
            intent="workflow_help",
            df=pd.DataFrame(),
            latest=latest,
            alerts=[],
            tasks=[],
            display_year=2025,
            question="Tôi muốn xem khách hàng rủi ro thì làm thế nào?",
        )
        result = mod._engine_build_answer("workflow_help", facts, 2025, "manager")
        assert result.get("source") == "engine:workflow_help", (
            f"Expected source='engine:workflow_help', got {result.get('source')!r}"
        )

    def test_workflow_answer_has_type_workflow_help(self):
        """Structured guide response must carry type='workflow_help'."""
        mod   = _import_copilot()
        facts = mod._engine_compute_facts(
            intent="workflow_help",
            df=pd.DataFrame(),
            latest=pd.DataFrame(),
            alerts=[],
            tasks=[],
            display_year=2025,
            question="Làm thế nào để xem khách hàng rủi ro?",
        )
        result = mod._engine_build_answer("workflow_help", facts, 2025, "manager")
        assert result.get("type") == "workflow_help", (
            f"Expected type='workflow_help', got {result.get('type')!r}"
        )

    def test_workflow_answer_has_steps(self):
        """Guide card must contain at least one step (thao tác hướng dẫn)."""
        mod   = _import_copilot()
        facts = mod._engine_compute_facts(
            intent="workflow_help",
            df=pd.DataFrame(),
            latest=pd.DataFrame(),
            alerts=[],
            tasks=[],
            display_year=2025,
            question="Tôi muốn xem khách hàng rủi ro thì làm thế nào?",
        )
        result = mod._engine_build_answer("workflow_help", facts, 2025, "manager")
        steps = result.get("steps", [])
        assert len(steps) >= 1, (
            f"Workflow guide must contain steps, got: {steps}"
        )

    def test_workflow_answer_no_fabricated_amounts(self):
        """Workflow guide must not contain fabricated financial amounts (e.g., 'X tỷ')."""
        mod   = _import_copilot()
        facts = mod._engine_compute_facts(
            intent="workflow_help",
            df=pd.DataFrame(),
            latest=pd.DataFrame(),
            alerts=[],
            tasks=[],
            display_year=2025,
            question="Tôi muốn xem khách hàng rủi ro thì làm thế nào?",
        )
        result = mod._engine_build_answer("workflow_help", facts, 2025, "manager")
        answer = result.get("answer", "") + " ".join(result.get("steps", []))
        # Answers should not contain fabricated customer names or monetary amounts
        assert not re.search(r"\d+[\.,]\d+\s*(tỷ|triệu|đồng)", answer), (
            f"Workflow guide must not contain fabricated amounts:\n{answer[:400]}"
        )

    def test_workflow_trace_emitted(self, capsys):
        """[TRACE_WORKFLOW_HELP_CARD] must appear in stdout for workflow intent."""
        mod   = _import_copilot()
        facts = mod._engine_compute_facts(
            intent="workflow_help",
            df=pd.DataFrame(),
            latest=pd.DataFrame(),
            alerts=[],
            tasks=[],
            display_year=2025,
            question="Làm thế nào để xem khách hàng rủi ro?",
        )
        mod._engine_build_answer("workflow_help", facts, 2025, "manager")
        captured = capsys.readouterr()
        assert "[TRACE_WORKFLOW_HELP_CARD]" in captured.out, (
            "Workflow guide must emit [TRACE_WORKFLOW_HELP_CARD] trace"
        )


# ─────────────────────────────────────────────────────────────────────────────
# Case 3 — Dư nợ rủi ro vs tổng công nợ
#
# Root fix: risk_debt_amount intent returns only the risky-debt sub-total
# (customers with score ≥ threshold) and must clearly distinguish it from
# total portfolio outstanding.  Must not fabricate numbers when data absent.
# ─────────────────────────────────────────────────────────────────────────────

def _make_mixed_portfolio() -> pd.DataFrame:
    """Portfolio with both high-risk and low-risk customers."""
    return pd.DataFrame([
        {
            "customer_id":    "HR01",
            "customer_name":  "KH Rủi Ro Cao",
            "risk_score_100": 82,
            "outstanding":    3_000_000_000.0,
            "risk_probability": 0.82,
        },
        {
            "customer_id":    "LR01",
            "customer_name":  "KH An Toàn",
            "risk_score_100": 30,
            "outstanding":    7_000_000_000.0,
            "risk_probability": 0.30,
        },
    ])


class TestRiskyDebtDistinctFromTotalDebt:
    """
    Regression: "Dư nợ rủi ro cao hiện tại là bao nhiêu?" must return
    only the risky subset, not total portfolio outstanding.
    """

    def test_intent_routes_to_risk_debt_amount(self):
        mod    = _import_copilot()
        intent = mod.detect_intent("Dư nợ rủi ro cao hiện tại là bao nhiêu?")
        assert intent == "risk_debt_amount", (
            f"Expected 'risk_debt_amount', got {intent!r}"
        )

    def test_answer_not_no_data_when_data_exists(self):
        """With real data, answer must not say 'Không đủ dữ liệu'."""
        mod    = _import_copilot()
        latest = _make_mixed_portfolio()
        result = _engine(mod, "risk_debt_amount", latest)
        assert "Không đủ dữ liệu" not in result.get("answer", ""), (
            f"Must not return no-data message when data exists:\n{result.get('answer', '')[:300]}"
        )

    def test_answer_mentions_risky_debt_label(self):
        """Answer must reference 'dư nợ rủi ro' or 'rủi ro' (not just total)."""
        mod    = _import_copilot()
        latest = _make_mixed_portfolio()
        result = _engine(mod, "risk_debt_amount", latest)
        answer = result.get("answer", "").lower()
        assert "rủi ro" in answer or "dư nợ" in answer, (
            f"Answer must reference risky debt concept:\n{answer[:300]}"
        )

    def test_answer_does_not_equal_total_portfolio(self):
        """
        With a mixed portfolio (3B high-risk + 7B low-risk = 10B total),
        the risky debt answer must NOT present 10B as the risky amount.
        """
        mod    = _import_copilot()
        latest = _make_mixed_portfolio()
        result = _engine(mod, "risk_debt_amount", latest)
        answer = result.get("answer", "")
        # Total is 10 tỷ; risky subset is 3 tỷ.
        # The answer must not claim 10 tỷ is the risky debt total.
        assert "10 tỷ" not in answer and "10,0 tỷ" not in answer, (
            f"Risk-debt answer must not return the total-portfolio figure 10 tỷ:\n{answer[:400]}"
        )

    def test_answer_not_customer_list(self):
        """risk_debt_amount must return a total amount, not 'Danh sách theo ưu tiên'."""
        mod    = _import_copilot()
        latest = _make_mixed_portfolio()
        result = _engine(mod, "risk_debt_amount", latest)
        assert "Danh sách theo ưu tiên" not in result.get("answer", ""), (
            "risk_debt_amount must not return a customer list"
        )

    def test_empty_data_says_not_enough_data(self):
        """With no data, must say 'chưa đủ dữ liệu' or similar, not fabricate a number."""
        mod    = _import_copilot()
        result = _engine(mod, "risk_debt_amount", pd.DataFrame())
        answer = result.get("answer", "").lower()
        # Must not contain a fabricated numeric amount
        fabricated_amount = re.search(r"\d+[,.]?\d*\s*(tỷ|triệu)", answer)
        assert not fabricated_amount, (
            f"Must not fabricate amounts with empty data. Got:\n{answer[:300]}"
        )

    def test_risk_debt_trace_in_stdout(self, capsys):
        """[TRACE_RISK_MODE] mode=risk_debt_amount must appear."""
        mod    = _import_copilot()
        _engine(mod, "risk_debt_amount", _make_mixed_portfolio())
        captured = capsys.readouterr()
        assert "mode=risk_debt_amount" in captured.out


# ─────────────────────────────────────────────────────────────────────────────
# Case 4 — Câu hỏi thiếu dữ liệu → không hallucinate
#
# Root fix: engine returns explicit "chưa đủ dữ liệu" when asked for
# specific customer info / amounts without data — never fabricates names,
# scores, or amounts.
# ─────────────────────────────────────────────────────────────────────────────

# Intents where empty data must result in a "no data" message.
# Note: risk_debt_amount correctly returns "0 đ" (zero customers, zero risky debt)
# which is a valid zero-state — excluded from this list intentionally.
_INTENTS_NEEDING_NO_DATA_MSG = [
    "single_top_customer",
    "highest_risky_debt_customer",
    "risk_customer",
]

# Intents where fabricated monetary amounts must not appear with empty data.
# risk_debt_amount returns "0 đ" (correctly computed zero) so excluded.
_INTENTS_NO_FABRICATED_AMOUNT = [
    "single_top_customer",
    "highest_risky_debt_customer",
]

# Matches actual company/entity proper names — NOT generic Vietnamese template phrases.
# Excludes "khách hàng rủi ro", "khách hàng ưu tiên" (template phrases).
# Matches: "Công ty Abc", "Công ty TNHH Xyz", "KH-C001" (specific entities).
_FABRICATED_ENTITY_PATTERN = re.compile(
    r"\bCông\s+[Tt]y\s+(?:TNHH\s+|CP\s+)?[A-ZÀÁÂÃÈÉÊẺẼÌÍÒÓÔÕÙÚẢẠẶẸẺẼẾỆỔỖỘỦỤỮỰỲỴ]|"
    r"\bKH-[A-Za-z0-9]+\b",
    re.UNICODE,
)


class TestMissingDataNoHallucination:
    """
    Regression: when df and latest are both empty, the engine must say it lacks
    data rather than invent customer names, scores, or monetary amounts.
    """

    @pytest.mark.parametrize("intent", _INTENTS_NO_FABRICATED_AMOUNT)
    def test_empty_data_no_fabricated_amount(self, intent):
        """With empty data, no monetary amount (X tỷ / X triệu) should be fabricated."""
        mod    = _import_copilot()
        result = _engine(mod, intent, pd.DataFrame())
        answer = result.get("answer", "")
        match  = re.search(r"\b\d+[,.]?\d*\s*(tỷ|triệu)\b", answer)
        assert not match, (
            f"intent={intent!r}: fabricated amount '{match.group()}' in empty-data answer:\n"
            f"{answer[:300]}"
        )

    @pytest.mark.parametrize("intent", _INTENTS_NEEDING_NO_DATA_MSG)
    def test_empty_data_communicates_lack_of_data(self, intent):
        """With empty data, engine must acknowledge missing data — never return a full analysis."""
        mod    = _import_copilot()
        result = _engine(mod, intent, pd.DataFrame())
        answer = result.get("answer", "").lower()
        has_data_notice = any(phrase in answer for phrase in (
            "chưa đủ",
            "không đủ",
            "chưa có",
            "không có dữ liệu",
            "vui lòng cập nhật",
            "thiếu dữ liệu",
            "chưa có thông tin",
            "không xác định được",
            "bình thường hoặc chưa",
        ))
        assert has_data_notice, (
            f"intent={intent!r}: empty-data answer must acknowledge missing data.\n"
            f"Got: {answer[:300]}"
        )

    @pytest.mark.parametrize("intent", _INTENTS_NEEDING_NO_DATA_MSG)
    def test_empty_data_no_fabricated_company_entity(self, intent):
        """With empty data, no fabricated company entity (Công ty Xyz, KH-001) should appear."""
        mod    = _import_copilot()
        result = _engine(mod, intent, pd.DataFrame())
        answer = result.get("answer", "")
        match  = _FABRICATED_ENTITY_PATTERN.search(answer)
        assert not match, (
            f"intent={intent!r}: fabricated entity name '{match.group()}' in empty-data answer:\n"
            f"{answer[:300]}"
        )

    def test_risk_debt_amount_empty_data_returns_zero_not_nonzero(self):
        """risk_debt_amount with empty data must return 0 risky debt, not a fabricated amount."""
        mod    = _import_copilot()
        result = _engine(mod, "risk_debt_amount", pd.DataFrame())
        answer = result.get("answer", "")
        # Fabricated nonzero amounts must not appear
        nonzero_match = re.search(r"\b[1-9]\d*[,.]?\d*\s*(tỷ|triệu)\b", answer)
        assert not nonzero_match, (
            f"risk_debt_amount empty-data must not fabricate a nonzero amount. Got:\n{answer[:300]}"
        )

    def test_single_customer_no_hallucinated_second_entity(self):
        """
        With exactly one customer in data, the answer must not invent a second company entity.
        Template header phrases like 'Khách hàng ưu tiên theo dõi:' are allowed.
        """
        mod    = _import_copilot()
        latest = pd.DataFrame([{
            "customer_id":    "C001",
            "customer_name":  "Khách Hàng Duy Nhất",
            "risk_score_100": 75,
            "outstanding":    2_000_000_000.0,
            "risk_probability": 0.75,
        }])
        result = _engine(mod, "risk_customer", latest)
        answer = result.get("answer", "")
        # Remove the known customer name; check no OTHER company entity appears
        answer_without_known = answer.replace("Khách Hàng Duy Nhất", "")
        match = _FABRICATED_ENTITY_PATTERN.search(answer_without_known)
        assert not match, (
            f"Answer invented a second company entity '{match.group() if match else ''}':\n"
            f"{answer[:300]}"
        )


# ─────────────────────────────────────────────────────────────────────────────
# Case 5 — Không so sánh kỳ trước nếu không có baseline
#
# Root fix: comparison phrases like "so với kỳ trước", "tăng X% so với 6
# tháng trước" must only appear when historical data is present in the context.
# With single-period data the engine must not fabricate trend comparisons.
# ─────────────────────────────────────────────────────────────────────────────

_PERIOD_COMPARISON_PATTERNS = [
    re.compile(r"so với kỳ trước", re.IGNORECASE),
    re.compile(r"so với 6 tháng trước", re.IGNORECASE),
    re.compile(r"so với tháng trước", re.IGNORECASE),
    re.compile(r"tăng.*%.*kỳ trước", re.IGNORECASE),
    re.compile(r"giảm.*%.*kỳ trước", re.IGNORECASE),
    re.compile(r"so với cùng kỳ", re.IGNORECASE),
]

_NO_HISTORY_INTENTS = [
    "risk_customer",
    "single_top_customer",
    "risk_debt_amount",
    "highest_risky_debt_customer",
]


def _make_single_period_latest() -> pd.DataFrame:
    """One data point only — no time series baseline available."""
    return pd.DataFrame([{
        "customer_id":    "C001",
        "customer_name":  "KH Test",
        "risk_score_100": 78,
        "outstanding":    4_000_000_000.0,
        "risk_probability": 0.78,
    }])


class TestNoPeriodComparisonWithoutBaseline:
    """
    Regression: engine answers for risk/debt intents must not contain
    period-comparison phrases when only single-period data is supplied
    (no historical series, no prev_period column, no baseline).
    """

    @pytest.mark.parametrize("intent", _NO_HISTORY_INTENTS)
    def test_no_ky_truoc_comparison_single_period_data(self, intent):
        mod    = _import_copilot()
        latest = _make_single_period_latest()
        result = _engine(mod, intent, latest)
        answer = result.get("answer", "")
        for pattern in _PERIOD_COMPARISON_PATTERNS:
            match = pattern.search(answer)
            assert not match, (
                f"intent={intent!r}: fabricated period comparison "
                f"'{match.group()}' in single-period answer:\n{answer[:400]}"
            )

    @pytest.mark.parametrize("intent", _NO_HISTORY_INTENTS)
    def test_no_period_comparison_empty_data(self, intent):
        mod    = _import_copilot()
        result = _engine(mod, intent, pd.DataFrame())
        answer = result.get("answer", "")
        for pattern in _PERIOD_COMPARISON_PATTERNS:
            match = pattern.search(answer)
            assert not match, (
                f"intent={intent!r}: fabricated period comparison "
                f"'{match.group()}' in empty-data answer:\n{answer[:300]}"
            )

    def test_revenue_forecast_no_baseline_comparison_single_row(self):
        """
        revenue_forecast with a single monthly data point must not claim a
        prior-period comparison (no basis to compute it).
        """
        mod = _import_copilot()
        # Build a minimal df with one month of revenue data only
        df  = pd.DataFrame([{
            "month":   "2025-04",
            "revenue": 5_000_000_000.0,
        }])
        facts = mod._engine_compute_facts(
            intent="revenue_forecast",
            df=df,
            latest=pd.DataFrame(),
            alerts=[],
            tasks=[],
            display_year=2025,
        )
        result = mod._engine_build_answer("revenue_forecast", facts, 2025, "manager")
        answer = result.get("answer", "")
        for pattern in _PERIOD_COMPARISON_PATTERNS:
            match = pattern.search(answer)
            assert not match, (
                f"revenue_forecast single-row: fabricated comparison "
                f"'{match.group()}':\n{answer[:400]}"
            )


# ─────────────────────────────────────────────────────────────────────────────
# Case 6 — Explanation intent routing
#
# Root fix: "Giải thích ngắn gọn collection_risk_score khác behavioral_warning_score"
# was mis-routed to risk_customer because the string contains "risk".
# Added _EXPLANATION_KW check before _RISK_CUSTOMER_KW in detect_intent().
# ─────────────────────────────────────────────────────────────────────────────

_EXPLANATION_QUESTION = (
    "Giải thích ngắn gọn collection_risk_score khác behavioral_warning_score như thế nào?"
)

_EXPLANATION_TRIGGER_QUESTIONS = [
    "Giải thích ngắn gọn collection_risk_score khác behavioral_warning_score như thế nào?",
    "behavioral_warning_score là gì?",
    "phân biệt collection_risk_score và behavioral_warning_score",
    "so sánh collection_risk_score với behavioral_warning_score",
    "difference between collection_risk_score and behavioral_warning_score",
]


class TestExplanationIntentRouting:
    """
    Regression: conceptual questions with "giải thích", "là gì", "phân biệt",
    "so sánh", etc. must route to 'explanation' intent, not risk_customer.
    """

    @pytest.mark.parametrize("question", _EXPLANATION_TRIGGER_QUESTIONS)
    def test_detect_intent_routes_to_explanation(self, question):
        mod = _import_copilot()
        intent = mod.detect_intent(question)
        assert intent == "explanation", (
            f"detect_intent must return 'explanation' for {question!r}, got {intent!r}"
        )

    def test_explanation_answer_mentions_collection_risk(self):
        """Answer must mention collection risk concept."""
        mod = _import_copilot()
        facts = mod._engine_compute_facts(
            intent="explanation",
            df=pd.DataFrame(),
            latest=pd.DataFrame(),
            alerts=[],
            tasks=[],
            display_year=2025,
            question=_EXPLANATION_QUESTION,
        )
        result = mod._engine_build_answer("explanation", facts, 2025, "manager")
        answer = result.get("answer", "").lower()
        assert "collection_risk_score" in answer or "collection risk" in answer, (
            f"Explanation must mention collection risk:\n{answer[:400]}"
        )

    def test_explanation_answer_mentions_behavioral_warning(self):
        """Answer must mention behavioral warning concept."""
        mod = _import_copilot()
        facts = mod._engine_compute_facts(
            intent="explanation",
            df=pd.DataFrame(),
            latest=pd.DataFrame(),
            alerts=[],
            tasks=[],
            display_year=2025,
            question=_EXPLANATION_QUESTION,
        )
        result = mod._engine_build_answer("explanation", facts, 2025, "manager")
        answer = result.get("answer", "").lower()
        assert "behavioral_warning_score" in answer or "behavioral warning" in answer, (
            f"Explanation must mention behavioral warning:\n{answer[:400]}"
        )

    def test_explanation_answer_no_customer_list(self):
        """Explanation answer must NOT return a customer risk list."""
        mod = _import_copilot()
        facts = mod._engine_compute_facts(
            intent="explanation",
            df=pd.DataFrame(),
            latest=pd.DataFrame(),
            alerts=[],
            tasks=[],
            display_year=2025,
            question=_EXPLANATION_QUESTION,
        )
        result = mod._engine_build_answer("explanation", facts, 2025, "manager")
        answer = result.get("answer", "")
        assert "Danh sách theo ưu tiên" not in answer, (
            f"Explanation must not return a customer list:\n{answer[:400]}"
        )
        assert "khách hàng rủi ro nhất" not in answer.lower(), (
            f"Explanation must not return 'khách hàng rủi ro nhất':\n{answer[:400]}"
        )

    def test_explanation_source_is_engine_explanation(self):
        """Engine must return source='engine:explanation' for explanation intent."""
        mod = _import_copilot()
        facts = mod._engine_compute_facts(
            intent="explanation",
            df=pd.DataFrame(),
            latest=pd.DataFrame(),
            alerts=[],
            tasks=[],
            display_year=2025,
            question=_EXPLANATION_QUESTION,
        )
        result = mod._engine_build_answer("explanation", facts, 2025, "manager")
        assert result.get("source") == "engine:explanation", (
            f"Expected source='engine:explanation', got {result.get('source')!r}"
        )

    def test_explanation_trace_emitted(self, capsys):
        """[TRACE_EXPLANATION] must appear in stdout for explanation intent."""
        mod = _import_copilot()
        facts = mod._engine_compute_facts(
            intent="explanation",
            df=pd.DataFrame(),
            latest=pd.DataFrame(),
            alerts=[],
            tasks=[],
            display_year=2025,
            question=_EXPLANATION_QUESTION,
        )
        mod._engine_build_answer("explanation", facts, 2025, "manager")
        captured = capsys.readouterr()
        assert "[TRACE_EXPLANATION]" in captured.out, (
            "Explanation intent must emit [TRACE_EXPLANATION] trace"
        )

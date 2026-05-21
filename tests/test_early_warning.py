"""
tests/test_early_warning.py

Regression tests for the early_warning_30d intent and answer format.

Requirements enforced here:
  1. Intent routing: early-warning questions → early_warning_30d, NOT risk_customer
  2. Output format: must contain "30 ngày tới", "Tuy nhiên", "Khuyến nghị"
  3. Output must use "ước tính" — never claim exact probability
  4. Output must NOT contain generic risk-list template strings
  5. [TRACE_EARLY_WARNING_30D] emitted to stdout
  6. _build_early_warning_facts returns rule-based, not fabricated values
"""
import io
import sys
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# ─── Helpers ─────────────────────────────────────────────────────────────────

def _import_copilot():
    try:
        import importlib
        return importlib.import_module("app.services.copilot_llm_service")
    except Exception as exc:
        pytest.skip(f"copilot_llm_service not importable: {exc}")


def _make_latest(n: int = 8) -> pd.DataFrame:
    """Minimal mart with all columns the facts builder reads."""
    rows = []
    for i in range(n):
        rows.append({
            "customer_name":                 f"Công ty Test {chr(65 + i)}",
            "risk_score_100":                55 + i * 3,
            "outstanding":                   (n - i) * 300_000_000.0,
            "risk_probability":              0.55 + i * 0.03,
            "aging_days_since_last_payment": 10 + i * 5,
        })
    return pd.DataFrame(rows)


def _make_no_delay_latest(n: int = 5) -> pd.DataFrame:
    """All customers have zero payment delay — signals pure score-based warning."""
    rows = []
    for i in range(n):
        rows.append({
            "customer_name":   f"Công ty Sạch {i}",
            "risk_score_100":  60 + i * 4,
            "outstanding":     (n - i) * 500_000_000.0,
            "risk_probability": 0.60 + i * 0.04,
            "aging_days_since_last_payment": 0,
        })
    return pd.DataFrame(rows)


def _make_empty_latest() -> pd.DataFrame:
    return pd.DataFrame(columns=["customer_name", "risk_score_100", "outstanding"])


# ─── 1. Intent routing ────────────────────────────────────────────────────────

class TestEarlyWarningIntentRouting:

    def test_30_ngay_toi_routes_early_warning(self):
        mod = _import_copilot()
        intent = mod.detect_intent("Khách nào có nguy cơ trễ hạn trong 30 ngày tới?")
        assert intent == "early_warning_30d", (
            f"'30 ngày tới' must route to early_warning_30d, got '{intent}'"
        )

    def test_sap_qua_han_routes_early_warning(self):
        mod = _import_copilot()
        intent = mod.detect_intent("Có khách nào sắp quá hạn không?")
        assert intent == "early_warning_30d", (
            f"'sắp quá hạn' must route to early_warning_30d, got '{intent}'"
        )

    def test_early_warning_keyword_routes_early_warning(self):
        mod = _import_copilot()
        intent = mod.detect_intent("Early warning khách hàng nào?")
        assert intent == "early_warning_30d", (
            f"'early warning' must route to early_warning_30d, got '{intent}'"
        )

    def test_nguy_co_tre_han_routes_early_warning(self):
        mod = _import_copilot()
        intent = mod.detect_intent("Khách hàng nào có nguy cơ trễ hạn?")
        assert intent == "early_warning_30d"

    def test_sap_tre_han_routes_early_warning(self):
        mod = _import_copilot()
        intent = mod.detect_intent("30 ngày tới khách nào dễ quá hạn?")
        assert intent == "early_warning_30d"

    def test_kha_nang_qua_han_routes_early_warning(self):
        mod = _import_copilot()
        intent = mod.detect_intent("Khả năng quá hạn của từng khách hàng?")
        assert intent == "early_warning_30d"

    def test_early_warning_does_not_route_to_risk_customer(self):
        """Early-warning questions must NOT fall through to generic risk_customer."""
        mod = _import_copilot()
        for question in [
            "Khách nào có nguy cơ trễ hạn trong 30 ngày tới?",
            "Có khách nào sắp quá hạn không?",
            "Early warning khách hàng nào?",
        ]:
            intent = mod.detect_intent(question)
            assert intent != "risk_customer", (
                f"'{question}' must not route to risk_customer, got '{intent}'"
            )

    def test_early_warning_does_not_route_to_revenue_forecast(self):
        """Phrases with 'ước tính'/'sắp' must not be mis-routed to revenue_forecast."""
        mod = _import_copilot()
        intent = mod.detect_intent("Ước tính khả năng quá hạn trong 30 ngày tới?")
        assert intent == "early_warning_30d", (
            f"Must route to early_warning_30d, not revenue_forecast, got '{intent}'"
        )

    def test_normal_risk_question_unaffected(self):
        """Regular risk-customer question must still route to risk_customer."""
        mod = _import_copilot()
        intent = mod.detect_intent("Khách hàng nào có rủi ro cao?")
        assert intent == "risk_customer"

    def test_revenue_forecast_unaffected(self):
        """Revenue forecast questions must still route correctly."""
        mod = _import_copilot()
        intent = mod.detect_intent("Dự báo doanh thu tháng tới là bao nhiêu?")
        assert intent == "revenue_forecast"


# ─── 2. _build_early_warning_facts ───────────────────────────────────────────

class TestBuildEarlyWarningFacts:

    def test_returns_top_warning_key(self):
        mod = _import_copilot()
        facts = mod._build_early_warning_facts(_make_latest())
        assert "top_warning" in facts

    def test_is_rule_based_flag(self):
        """is_rule_based=True when ML model is not available (rule-based fallback path)."""
        mod = _import_copilot()
        with mock.patch.object(mod, "_EW_ML_AVAILABLE", False):
            facts = mod._build_early_warning_facts(_make_latest())
        assert facts.get("is_rule_based") is True, "is_rule_based must be True in fallback"

    def test_top_warning_has_required_fields(self):
        mod = _import_copilot()
        facts = mod._build_early_warning_facts(_make_latest())
        top = facts.get("top_warning")
        assert top is not None, "top_warning must not be None for non-empty data"
        required = {
            "customer_name", "current_overdue_status", "early_warning_score",
            "warning_band", "current_outstanding_fmt", "signals",
            "suggested_preventive_actions",
        }
        missing = required - set(top.keys())
        assert not missing, f"top_warning missing fields: {missing}"

    def test_warning_band_valid_values(self):
        mod = _import_copilot()
        facts = mod._build_early_warning_facts(_make_latest())
        band = facts["top_warning"]["warning_band"]
        assert band in ("Cao", "Trung bình", "Thấp"), f"Unexpected band: {band}"

    def test_score_in_valid_range(self):
        mod = _import_copilot()
        facts = mod._build_early_warning_facts(_make_latest())
        score = facts["top_warning"]["early_warning_score"]
        assert 0.0 <= score <= 97.0, f"Score {score} out of valid range [0, 97]"

    def test_score_never_100(self):
        """Rule-based score must never claim 100% certainty."""
        mod = _import_copilot()
        facts = mod._build_early_warning_facts(_make_latest(n=20))
        score = facts["top_warning"]["early_warning_score"]
        assert score < 100.0, f"Score must not be 100, got {score}"

    def test_empty_dataframe_returns_none_warning(self):
        mod = _import_copilot()
        facts = mod._build_early_warning_facts(_make_empty_latest())
        assert facts.get("top_warning") is None

    def test_signals_list_not_empty_for_valid_data(self):
        mod = _import_copilot()
        facts = mod._build_early_warning_facts(_make_latest())
        signals = facts["top_warning"].get("signals", [])
        assert len(signals) >= 1, "signals must contain at least one entry for risky data"

    def test_suggested_actions_not_empty(self):
        mod = _import_copilot()
        facts = mod._build_early_warning_facts(_make_latest())
        actions = facts["top_warning"].get("suggested_preventive_actions", [])
        assert len(actions) >= 1, "suggested_preventive_actions must not be empty"


# ─── 3. _format_early_warning_answer output format ───────────────────────────

class TestFormatEarlyWarningAnswer:

    def _get_answer(self, mod, latest=None):
        if latest is None:
            latest = _make_latest()
        facts = mod._build_early_warning_facts(latest)
        result = mod._format_early_warning_answer(facts)
        return result

    def test_answer_contains_30_ngay_toi(self):
        mod = _import_copilot()
        result = self._get_answer(mod)
        assert "30 ngày tới" in result["answer"], (
            "Answer must contain '30 ngày tới'"
        )

    def test_answer_contains_tuy_nhien(self):
        mod = _import_copilot()
        result = self._get_answer(mod)
        assert "Tuy nhiên" in result["answer"], (
            "Answer must contain 'Tuy nhiên'"
        )

    def test_answer_contains_khuyen_nghi(self):
        mod = _import_copilot()
        result = self._get_answer(mod)
        assert "Khuyến nghị" in result["answer"], (
            "Answer must contain 'Khuyến nghị'"
        )

    def test_answer_uses_uoc_tinh_not_chinh_xac(self):
        """Rule-based fallback answer uses 'ước tính'; never 'xác suất chính xác'."""
        mod = _import_copilot()
        with mock.patch.object(mod, "_EW_ML_AVAILABLE", False):
            result = self._get_answer(mod)
        answer = result["answer"]
        assert "ước tính" in answer, "Rule-based answer must say 'ước tính'"
        assert "xác suất chính xác" not in answer, (
            "Answer must not claim 'xác suất chính xác'"
        )

    def test_answer_does_not_use_generic_list_template(self):
        """Must not contain old portfolio-list header strings."""
        mod = _import_copilot()
        result = self._get_answer(mod)
        answer = result["answer"]
        forbidden = [
            "Tổng quan danh mục",
            "Top 10 theo ưu tiên thu hồi",
            "điểm cảnh báo AI cao (≥70)",
        ]
        for phrase in forbidden:
            assert phrase not in answer, (
                f"Answer must not contain forbidden phrase: '{phrase}'"
            )

    def test_answer_has_source_engine_early_warning(self):
        mod = _import_copilot()
        result = self._get_answer(mod)
        assert result.get("source") == "engine:early_warning_30d"

    def test_answer_has_action_true(self):
        mod = _import_copilot()
        result = self._get_answer(mod)
        assert result.get("has_action") is True

    def test_items_include_warning_band(self):
        mod = _import_copilot()
        result = self._get_answer(mod)
        labels = [item["label"] for item in result.get("items", [])]
        assert any("30 ngày tới" in lbl for lbl in labels), (
            "items must include 'Mức cảnh báo 30 ngày tới'"
        )

    def test_empty_data_returns_no_warning_message(self):
        mod = _import_copilot()
        result = self._get_answer(mod, latest=_make_empty_latest())
        assert result.get("has_action") is False
        assert "chưa phát hiện" in result["answer"].lower() or "chưa có" in result["answer"].lower()

    def test_no_delay_still_shows_score_signal(self):
        """Even with zero payment delay, a high risk score should produce a signal."""
        mod = _import_copilot()
        facts = mod._build_early_warning_facts(_make_no_delay_latest())
        result = mod._format_early_warning_answer(facts)
        assert "Tuy nhiên" in result["answer"], (
            "Answer must still have 'Tuy nhiên' section even without delay data"
        )


# ─── 6. Customer-type normalisation ──────────────────────────────────────────

class TestCustomerTypeNormalization:
    """Verify that government/bank/state-owned entities are structurally capped."""

    @staticmethod
    def _make_gov() -> pd.DataFrame:
        """State bank with very high raw risk signals."""
        return pd.DataFrame([{
            "customer_name":                 "Ngân hàng Chính Sách Xã Hội",
            "risk_score_100":                100,
            "outstanding":                   1_000_000_000.0,
            "risk_probability":              0.79,
            "aging_days_since_last_payment": 45,
        }])

    @staticmethod
    def _make_bank() -> pd.DataFrame:
        return pd.DataFrame([{
            "customer_name":                 "Ngân hàng TMCP Việt Nam Thịnh Vượng",
            "risk_score_100":                90,
            "outstanding":                   2_000_000_000.0,
            "risk_probability":              0.80,
            "aging_days_since_last_payment": 30,
        }])

    @staticmethod
    def _make_construction() -> pd.DataFrame:
        return pd.DataFrame([{
            "customer_name":                 "Công ty TNHH Xây dựng Trường Thành",
            "risk_score_100":                80,
            "outstanding":                   500_000_000.0,
            "risk_probability":              0.75,
            "aging_days_since_last_payment": 40,
        }])

    # ── 6.1 detect_customer_type ──────────────────────────────────────────────

    def test_detect_government(self):
        mod = _import_copilot()
        ctype = mod._detect_customer_type("Ngân hàng Chính Sách Xã Hội")
        assert ctype == "government", f"Expected government, got '{ctype}'"

    def test_detect_bank(self):
        mod = _import_copilot()
        ctype = mod._detect_customer_type("Ngân hàng TMCP Việt Nam")
        assert ctype == "bank", f"Expected bank, got '{ctype}'"

    def test_detect_state_owned(self):
        mod = _import_copilot()
        ctype = mod._detect_customer_type("Tổng Công Ty Điện Lực Miền Nam")
        assert ctype == "state_owned", f"Expected state_owned, got '{ctype}'"

    def test_detect_sme_construction(self):
        mod = _import_copilot()
        ctype = mod._detect_customer_type("Công ty TNHH Xây dựng Trường Thành")
        assert ctype == "sme", f"Expected sme, got '{ctype}'"

    def test_detect_enterprise_default(self):
        mod = _import_copilot()
        ctype = mod._detect_customer_type("Công ty TNHH Thương Mại ABC")
        assert ctype == "enterprise", f"Expected enterprise, got '{ctype}'"

    # ── 6.2 score caps ────────────────────────────────────────────────────────

    def test_government_customer_never_exceeds_35(self):
        mod = _import_copilot()
        facts = mod._build_early_warning_facts(self._make_gov())
        score = facts["top_warning"]["early_warning_score"]
        assert score <= 35.0, (
            f"Government customer score {score:.1f} must be capped at 35%"
        )

    def test_bank_customer_never_exceeds_40(self):
        mod = _import_copilot()
        facts = mod._build_early_warning_facts(self._make_bank())
        score = facts["top_warning"]["early_warning_score"]
        assert score <= 40.0, (
            f"Bank customer score {score:.1f} must be capped at 40%"
        )

    def test_private_construction_can_exceed_70(self):
        """Private construction/SME carries higher risk — score should exceed 70."""
        mod = _import_copilot()
        facts = mod._build_early_warning_facts(self._make_construction())
        score = facts["top_warning"]["early_warning_score"]
        assert score > 70.0, (
            f"Construction company score {score:.1f} should exceed 70 but doesn't"
        )

    # ── 6.3 normalisation affects final probability ───────────────────────────

    def test_normalization_reduces_government_score_vs_generic(self):
        """Government-named customer must score lower than an identical generic customer."""
        mod = _import_copilot()
        gov_facts = mod._build_early_warning_facts(self._make_gov())

        generic = self._make_gov().copy()
        generic["customer_name"] = "Công ty TNHH Sản Xuất XYZ"
        generic_facts = mod._build_early_warning_facts(generic)

        gov_score  = gov_facts["top_warning"]["early_warning_score"]
        base_score = generic_facts["top_warning"]["early_warning_score"]
        assert gov_score < base_score, (
            f"Government score {gov_score:.1f} must be < generic score {base_score:.1f}"
        )

    def test_customer_type_stored_in_facts(self):
        mod = _import_copilot()
        facts = mod._build_early_warning_facts(self._make_gov())
        ctype = facts["top_warning"].get("customer_type")
        assert ctype == "government", f"Expected customer_type='government', got '{ctype}'"

    def test_normalization_note_in_facts(self):
        mod = _import_copilot()
        facts = mod._build_early_warning_facts(self._make_gov())
        note = facts["top_warning"].get("normalization_note")
        assert note is not None, "normalization_note must be set for government customer"
        assert "điều chỉnh giảm" in note, f"Note must mention adjustment, got: '{note}'"

    # ── 6.4 explanation in formatted answer ──────────────────────────────────

    def test_normalization_explanation_in_answer(self):
        """Government customer answer must include the Vietnamese adjustment note."""
        mod = _import_copilot()
        facts = mod._build_early_warning_facts(self._make_gov())
        result = mod._format_early_warning_answer(facts)
        assert "điều chỉnh giảm" in result["answer"], (
            "Formatted answer must contain normalisation explanation for government customer"
        )

    def test_enterprise_has_no_normalization_note(self):
        """Generic enterprise customer must NOT receive a normalisation explanation."""
        mod = _import_copilot()
        generic = self._make_gov().copy()
        generic["customer_name"] = "Công ty TNHH Thương Mại ABC"
        facts = mod._build_early_warning_facts(generic)
        note = facts["top_warning"].get("normalization_note")
        assert note is None, f"Enterprise should have no normalization_note, got: '{note}'"

    # ── 6.5 TRACE emission ────────────────────────────────────────────────────

    def test_trace_emitted_for_government_customer(self):
        """[TRACE_CUSTOMER_TYPE_NORMALIZATION] must be printed for government customer."""
        mod = _import_copilot()

        captured = io.StringIO()
        sys.stdout = captured
        try:
            mod._build_early_warning_facts(self._make_gov())
        finally:
            sys.stdout = sys.__stdout__

        output = captured.getvalue()
        assert "[TRACE_CUSTOMER_TYPE_NORMALIZATION]" in output, (
            "_build_early_warning_facts must emit [TRACE_CUSTOMER_TYPE_NORMALIZATION] "
            "for government customer"
        )

    def test_trace_not_emitted_for_enterprise(self):
        """[TRACE_CUSTOMER_TYPE_NORMALIZATION] must NOT appear for a plain enterprise."""
        mod = _import_copilot()
        generic = self._make_gov().copy()
        generic["customer_name"] = "Công ty TNHH Thương Mại ABC"

        captured = io.StringIO()
        sys.stdout = captured
        try:
            mod._build_early_warning_facts(generic)
        finally:
            sys.stdout = sys.__stdout__

        output = captured.getvalue()
        assert "[TRACE_CUSTOMER_TYPE_NORMALIZATION]" not in output, (
            "TRACE_CUSTOMER_TYPE_NORMALIZATION must not appear for plain enterprise"
        )


# ─── 4. TRACE emission ───────────────────────────────────────────────────────

class TestEarlyWarningTrace:

    def test_trace_emitted_to_stdout(self):
        mod = _import_copilot()
        facts = mod._build_early_warning_facts(_make_latest())

        captured = io.StringIO()
        sys.stdout = captured
        try:
            mod._format_early_warning_answer(facts)
        finally:
            sys.stdout = sys.__stdout__

        output = captured.getvalue()
        assert "[TRACE_EARLY_WARNING_30D]" in output, (
            "_format_early_warning_answer must emit [TRACE_EARLY_WARNING_30D] to stdout"
        )

    def test_engine_compute_facts_emits_trace(self):
        """_engine_compute_facts with early_warning_30d intent must emit trace."""
        import pandas as pd
        mod = _import_copilot()
        latest = _make_latest()
        df = pd.DataFrame({"total_sales": [1e9], "total_payment": [0.8e9], "month": ["2024-01"]})

        captured = io.StringIO()
        sys.stdout = captured
        try:
            mod._engine_compute_facts(
                intent="early_warning_30d",
                df=df,
                latest=latest,
                alerts=[],
                tasks=[],
                display_year=2024,
                question="Khách nào có nguy cơ trễ hạn?",
            )
        finally:
            sys.stdout = sys.__stdout__

        output = captured.getvalue()
        assert "[TRACE_EARLY_WARNING_30D]" in output


# ─── 5. Engine build answer integration ──────────────────────────────────────

class TestEngineAnswerIntegration:

    def test_engine_build_answer_early_warning(self):
        mod = _import_copilot()
        facts = mod._build_early_warning_facts(_make_latest())
        result = mod._engine_build_answer(
            intent="early_warning_30d",
            facts=facts,
            display_year=2024,
            role="admin",
        )
        assert isinstance(result, dict)
        assert "answer" in result
        assert "30 ngày tới" in result["answer"]
        assert "Khuyến nghị" in result["answer"]
        assert result.get("source") == "engine:early_warning_30d"

    def test_full_pipeline_routing(self):
        """Simulate a full intent → facts → answer pipeline (rule-based fallback path)."""
        import pandas as pd
        mod = _import_copilot()
        question = "Khách nào có nguy cơ trễ hạn trong 30 ngày tới?"
        latest = _make_latest()
        df = pd.DataFrame({"total_sales": [1e9], "total_payment": [0.8e9], "month": ["2024-01"]})

        intent = mod.detect_intent(question)
        assert intent == "early_warning_30d"

        with mock.patch.object(mod, "_EW_ML_AVAILABLE", False):
            facts = mod._engine_compute_facts(
                intent=intent,
                df=df,
                latest=latest,
                alerts=[],
                tasks=[],
                display_year=2024,
                question=question,
            )
            assert facts.get("is_rule_based") is True

            result = mod._engine_build_answer(
                intent=intent,
                facts=facts,
                display_year=2024,
                role="admin",
            )
        answer = result["answer"]
        assert "30 ngày tới" in answer
        assert "Tuy nhiên" in answer
        assert "Khuyến nghị" in answer
        assert "ước tính" in answer
        assert "xác suất chính xác" not in answer
        assert "Tổng quan danh mục" not in answer


# ─── 7. Concentration-risk signal thresholds ─────────────────────────────────

class TestConcentrationSignal:
    """Verify that debt-concentration signals are driven by the numeric ratio,
    never by median comparisons that can produce '0.0%' with 'cao'."""

    @staticmethod
    def _make_ratio(ratio_pct: float, total: float = 1_000_000_000.0) -> pd.DataFrame:
        """
        Build a two-row DataFrame where the top customer holds exactly `ratio_pct`%
        of the total portfolio outstanding.
        The top customer has risk_score=80 so it ranks first.
        """
        main_out  = total * ratio_pct / 100.0
        filler_out = total - main_out
        return pd.DataFrame([
            {
                "customer_name":                 "Cong ty Test Chinh",
                "risk_score_100":                80,
                "outstanding":                   main_out,
                "risk_probability":              0.65,
                "aging_days_since_last_payment": 20,
            },
            {
                "customer_name":                 "Cong ty Filler",
                "risk_score_100":                10,
                "outstanding":                   filler_out,
                "risk_probability":              0.10,
                "aging_days_since_last_payment": 0,
            },
        ])

    def _get_signals(self, ratio_pct: float) -> list:
        mod = _import_copilot()
        # Concentration signal tests verify rule-based path behavior
        with mock.patch.object(mod, "_EW_ML_AVAILABLE", False):
            facts = mod._build_early_warning_facts(self._make_ratio(ratio_pct))
        return facts["top_warning"]["signals"]

    # ── 7.1 boundary tests ────────────────────────────────────────────────────

    def test_zero_pct_no_concentration_signal(self):
        """0% share must produce no concentration signal."""
        signals = self._get_signals(0.0)
        conc = [s for s in signals if "danh mục" in s]
        assert not conc, f"0% ratio must not produce any concentration signal, got: {conc}"

    def test_three_pct_no_concentration_signal(self):
        """3% share is below the 5% threshold — no concentration signal."""
        signals = self._get_signals(3.0)
        conc = [s for s in signals if "danh mục" in s]
        assert not conc, f"3% ratio must not produce any concentration signal, got: {conc}"

    def test_eight_pct_dang_chu_y(self):
        """8% share (>= 5%, < 15%) → 'đáng chú ý' label."""
        signals = self._get_signals(8.0)
        conc = [s for s in signals if "danh mục" in s]
        assert conc, "8% ratio must produce a concentration signal"
        assert any("đáng chú ý" in s for s in conc), (
            f"8% ratio must say 'đáng chú ý', got: {conc}"
        )
        assert not any("tỷ trọng cao" in s for s in conc), (
            f"8% ratio must NOT say 'tỷ trọng cao', got: {conc}"
        )

    def test_twenty_pct_ty_trong_cao(self):
        """20% share (>= 15%) → 'tỷ trọng cao' label."""
        signals = self._get_signals(20.0)
        conc = [s for s in signals if "danh mục" in s]
        assert conc, "20% ratio must produce a concentration signal"
        assert any("tỷ trọng cao" in s for s in conc), (
            f"20% ratio must say 'tỷ trọng cao', got: {conc}"
        )

    # ── 7.2 label consistency ─────────────────────────────────────────────────

    def test_low_ratio_never_labeled_cao(self):
        """Any ratio < 5% must never produce a 'cao' concentration message."""
        mod = _import_copilot()
        for pct in (0.0, 1.0, 2.5, 4.9):
            signals = self._get_signals(pct)
            bad = [s for s in signals if "cao" in s and "danh mục" in s]
            assert not bad, (
                f"{pct}% ratio must not produce a 'cao' concentration signal, got: {bad}"
            )

    def test_exactly_five_pct_dang_chu_y(self):
        """Exactly 5% is the lower boundary for 'đáng chú ý'."""
        signals = self._get_signals(5.0)
        conc = [s for s in signals if "danh mục" in s]
        assert conc, "5.0% ratio must trigger a concentration signal"
        assert any("đáng chú ý" in s for s in conc), (
            f"5.0% must produce 'đáng chú ý', got: {conc}"
        )

    def test_exactly_fifteen_pct_cao(self):
        """Exactly 15% is the boundary for 'tỷ trọng cao'."""
        signals = self._get_signals(15.0)
        conc = [s for s in signals if "danh mục" in s]
        assert conc, "15.0% ratio must trigger a concentration signal"
        assert any("tỷ trọng cao" in s for s in conc), (
            f"15.0% must produce 'tỷ trọng cao', got: {conc}"
        )

    # ── 7.3 TRACE emission ────────────────────────────────────────────────────

    def test_trace_concentration_signal_emitted(self):
        """[TRACE_CONCENTRATION_SIGNAL] must be printed in the rule-based path."""
        mod = _import_copilot()
        captured = io.StringIO()
        sys.stdout = captured
        try:
            with mock.patch.object(mod, "_EW_ML_AVAILABLE", False):
                mod._build_early_warning_facts(self._make_ratio(20.0))
        finally:
            sys.stdout = sys.__stdout__

        output = captured.getvalue()
        assert "[TRACE_CONCENTRATION_SIGNAL]" in output, (
            "_build_early_warning_facts must emit [TRACE_CONCENTRATION_SIGNAL]"
        )

    def test_trace_contains_ratio_value(self):
        """Trace must include the numeric ratio (rule-based path)."""
        mod = _import_copilot()
        captured = io.StringIO()
        sys.stdout = captured
        try:
            with mock.patch.object(mod, "_EW_ML_AVAILABLE", False):
                mod._build_early_warning_facts(self._make_ratio(20.0))
        finally:
            sys.stdout = sys.__stdout__

        output = captured.getvalue()
        assert "ratio=" in output, f"Trace must contain ratio=, got: {output!r}"

    def test_trace_signal_added_false_for_low_ratio(self):
        """signal_added=False must appear in trace when ratio < 5% (rule-based path)."""
        mod = _import_copilot()
        captured = io.StringIO()
        sys.stdout = captured
        try:
            with mock.patch.object(mod, "_EW_ML_AVAILABLE", False):
                mod._build_early_warning_facts(self._make_ratio(3.0))
        finally:
            sys.stdout = sys.__stdout__

        output = captured.getvalue()
        assert "signal_added=False" in output, (
            f"Low ratio must emit signal_added=False, got: {output!r}"
        )

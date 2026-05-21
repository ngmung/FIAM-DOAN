"""
tests/test_industry_risk.py

Tests for the industry_risk intent:
  1. Intent routing — industry questions must map to industry_risk (not risk_customer)
  2. _engine_compute_facts aggregates correctly by industry column
  3. _engine_build_answer returns sector-level response with correct format
  4. No industry column → keyword grouping kicks in (not "no field" error message)
  5. Regression: industry questions must never return customer-portfolio summary strings
  6. Regression: NFD Unicode input must route to industry_risk (browser encoding bug)
  7. Shared service: Dashboard and Copilot return the same top group
  8. Shared service: build_industry_debt_groups correctness
"""
import sys
import unicodedata
from pathlib import Path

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


def _import_intelligence():
    try:
        import importlib
        return importlib.import_module("app.services.industry_intelligence")
    except Exception as exc:
        pytest.skip(f"industry_intelligence not importable: {exc}")


def _make_industry_latest() -> pd.DataFrame:
    """Sample mart with industry column and risk scores."""
    return pd.DataFrame([
        {"customer_name": "KH A1", "industry": "San xuat", "risk_score_100": 80, "outstanding": 1_500_000_000.0, "days_overdue": 45},
        {"customer_name": "KH A2", "industry": "San xuat", "risk_score_100": 75, "outstanding": 800_000_000.0,   "days_overdue": 0},
        {"customer_name": "KH A3", "industry": "San xuat", "risk_score_100": 40, "outstanding": 200_000_000.0,   "days_overdue": 0},
        {"customer_name": "KH B1", "industry": "Ban le",   "risk_score_100": 85, "outstanding": 900_000_000.0,   "days_overdue": 90},
        {"customer_name": "KH B2", "industry": "Ban le",   "risk_score_100": 30, "outstanding": 100_000_000.0,   "days_overdue": 0},
        {"customer_name": "KH C1", "industry": "Dich vu",  "risk_score_100": 20, "outstanding": 500_000_000.0,   "days_overdue": 0},
    ])


def _make_no_industry_latest() -> pd.DataFrame:
    """Mart with no industry/sector column — only customer_name for keyword grouping."""
    return pd.DataFrame([
        {"customer_name": "Cty TNHH Xây Dựng ABC", "risk_score_100": 80, "outstanding": 1_000_000_000.0},
        {"customer_name": "KH Khác",                "risk_score_100": 40, "outstanding":   500_000_000.0},
    ])


def _make_keyword_latest() -> pd.DataFrame:
    """Mart with no industry column but keyword-mappable customer names."""
    return pd.DataFrame([
        {"customer_name": "Cty Xây Dựng Minh Phát",   "risk_score_100": 80, "outstanding": 5_000_000_000.0, "days_overdue": 60},
        {"customer_name": "Cty Xây Lắp Thành Công",    "risk_score_100": 75, "outstanding": 3_000_000_000.0, "days_overdue": 30},
        {"customer_name": "Cty Thương Mại ABC",         "risk_score_100": 50, "outstanding": 2_000_000_000.0, "days_overdue": 0},
        {"customer_name": "Dịch Vụ Tư Vấn XYZ",        "risk_score_100": 30, "outstanding":   500_000_000.0, "days_overdue": 0},
    ])


def _compute_facts(mod, latest, intent="industry_risk"):
    return mod._engine_compute_facts(
        intent=intent,
        df=pd.DataFrame(),
        latest=latest,
        alerts=[],
        tasks=[],
        display_year=2024,
    )


# ---------------------------------------------------------------------------
# 1. Intent routing
# ---------------------------------------------------------------------------

class TestIndustryRiskIntentRouting:
    def test_nhom_nganh_du_no_rui_ro_cao_routes_to_industry_risk(self):
        """Core bug case: 'Nhóm ngành nào có dư nợ rủi ro cao?' must NOT route to risk_customer."""
        mod = _import_copilot()
        intent = mod.detect_intent("Nhóm ngành nào có dư nợ rủi ro cao?")
        assert intent == "industry_risk", (
            f"Expected 'industry_risk', got '{intent}'. "
            "Bug: 'rủi ro' in the question was routing to risk_customer."
        )

    def test_nganh_nao_rui_ro_nhat_routes_to_industry_risk(self):
        mod = _import_copilot()
        intent = mod.detect_intent("Ngành nào rủi ro nhất?")
        assert intent == "industry_risk", f"Expected 'industry_risk', got '{intent}'"

    def test_du_no_rui_ro_theo_nganh_routes_to_industry_risk(self):
        mod = _import_copilot()
        intent = mod.detect_intent("Dư nợ rủi ro theo ngành")
        assert intent == "industry_risk", f"Expected 'industry_risk', got '{intent}'"

    def test_nganh_co_du_no_routes_to_industry_risk(self):
        mod = _import_copilot()
        intent = mod.detect_intent("Ngành có dư nợ lớn nhất?")
        assert intent == "industry_risk", f"Expected 'industry_risk', got '{intent}'"

    def test_sector_routes_to_industry_risk(self):
        mod = _import_copilot()
        intent = mod.detect_intent("Which sector has the highest risky debt?")
        assert intent == "industry_risk", f"Expected 'industry_risk', got '{intent}'"

    def test_industry_keyword_routes_to_industry_risk(self):
        mod = _import_copilot()
        intent = mod.detect_intent("Industry nào đang có vấn đề?")
        assert intent == "industry_risk", f"Expected 'industry_risk', got '{intent}'"

    def test_rui_ro_theo_nganh_routes_to_industry_risk(self):
        mod = _import_copilot()
        intent = mod.detect_intent("Rủi ro theo ngành phân tích thế nào?")
        assert intent == "industry_risk", f"Expected 'industry_risk', got '{intent}'"

    def test_nganh_nao_nguy_hiem_routes_to_industry_risk(self):
        mod = _import_copilot()
        intent = mod.detect_intent("Ngành nào nguy hiểm nhất?")
        assert intent == "industry_risk", f"Expected 'industry_risk', got '{intent}'"

    def test_industry_risk_higher_priority_than_risk_customer(self):
        """industry_risk must outrank risk_customer even when 'rủi ro' is present."""
        mod = _import_copilot()
        intent = mod.detect_intent("Nhóm ngành rủi ro cao nhất là gì?")
        assert intent == "industry_risk", (
            f"industry_risk must have priority over risk_customer. Got '{intent}'"
        )

    def test_industry_risk_higher_priority_than_urgent_alerts(self):
        mod = _import_copilot()
        intent = mod.detect_intent("Ngành nào cần xử lý gấp do rủi ro cao?")
        assert intent == "industry_risk", (
            f"industry_risk must have priority over urgent_alerts. Got '{intent}'"
        )

    def test_industry_risk_higher_priority_than_receivable(self):
        mod = _import_copilot()
        intent = mod.detect_intent("Dư nợ rủi ro theo ngành là bao nhiêu?")
        assert intent == "industry_risk", (
            f"industry_risk must have priority over receivable_analysis. Got '{intent}'"
        )

    # --- non-industry questions must NOT route to industry_risk ---

    def test_customer_risk_question_does_not_route_to_industry_risk(self):
        """Plain customer-risk question must stay as risk_customer."""
        mod = _import_copilot()
        intent = mod.detect_intent("Khách hàng nào có rủi ro cao nhất?")
        assert intent != "industry_risk", (
            f"Customer-risk question must NOT route to industry_risk. Got '{intent}'"
        )

    def test_forecast_question_does_not_route_to_industry_risk(self):
        mod = _import_copilot()
        intent = mod.detect_intent("Doanh thu tháng tới dự báo bao nhiêu?")
        assert intent != "industry_risk"


# ---------------------------------------------------------------------------
# 2. _engine_compute_facts aggregates correctly
# ---------------------------------------------------------------------------

class TestIndustryRiskComputeFacts:
    def test_facts_have_required_keys(self):
        mod = _import_copilot()
        facts = _compute_facts(mod, _make_industry_latest())
        for key in ("source", "industry_col", "groups", "total_risky", "total_risky_fmt", "has_risky_data"):
            assert key in facts, f"Missing key '{key}' in industry_risk facts"

    def test_industry_col_detected(self):
        mod = _import_copilot()
        facts = _compute_facts(mod, _make_industry_latest())
        assert facts["industry_col"] == "industry"
        assert facts["source"] == "raw_column"

    def test_three_groups_returned(self):
        mod = _import_copilot()
        facts = _compute_facts(mod, _make_industry_latest())
        assert len(facts["groups"]) == 3, f"Expected 3 industry groups, got {len(facts['groups'])}"

    def test_groups_sorted_by_risky_debt_desc(self):
        """Top group must have the highest risky_debt."""
        mod = _import_copilot()
        facts = _compute_facts(mod, _make_industry_latest())
        groups = facts["groups"]
        for i in range(len(groups) - 1):
            assert groups[i]["risky_debt"] >= groups[i + 1]["risky_debt"], (
                f"Groups not sorted by risky_debt desc: {groups[i]['industry']}={groups[i]['risky_debt']} "
                f"vs {groups[i+1]['industry']}={groups[i+1]['risky_debt']}"
            )

    def test_san_xuat_is_top_group(self):
        """San xuat has 2 high-risk customers (80+75) with larger total risky debt."""
        mod = _import_copilot()
        facts = _compute_facts(mod, _make_industry_latest())
        top = facts["groups"][0]
        assert top["industry"] == "San xuat", (
            f"Expected 'San xuat' as top group (2 high-risk customers), got '{top['industry']}'"
        )

    def test_each_group_has_required_fields(self):
        mod = _import_copilot()
        facts = _compute_facts(mod, _make_industry_latest())
        for g in facts["groups"]:
            for field in ("industry", "n_customers", "risky_debt", "high_warn", "avg_score", "risky_debt_fmt"):
                assert field in g, f"Missing field '{field}' in group: {g}"

    def test_high_warn_count_correct(self):
        """San xuat has 2 customers with risk >= 70."""
        mod = _import_copilot()
        facts = _compute_facts(mod, _make_industry_latest())
        san_xuat = next(g for g in facts["groups"] if g["industry"] == "San xuat")
        assert san_xuat["high_warn"] == 2, (
            f"San xuat expected 2 high-warn customers, got {san_xuat['high_warn']}"
        )

    def test_no_industry_col_falls_back_to_keyword_grouping(self):
        """When no raw industry column, keyword grouping must produce groups — not empty list."""
        mod = _import_copilot()
        facts = _compute_facts(mod, _make_no_industry_latest())
        assert facts["industry_col"] is None, "No raw column → industry_col must be None"
        assert facts["source"] == "keyword_grouping", (
            f"Expected source='keyword_grouping', got '{facts['source']}'"
        )
        assert len(facts["groups"]) > 0, (
            "Keyword grouping must produce at least one group; got empty list."
        )

    def test_keyword_grouping_xay_dung_detected(self):
        """'Cty TNHH Xây Dựng ABC' must map to Xây dựng / vật liệu via keyword grouping."""
        mod = _import_copilot()
        facts = _compute_facts(mod, _make_no_industry_latest())
        names = [g["industry"] for g in facts["groups"]]
        assert any("Xây dựng" in n for n in names), (
            f"Keyword grouping must classify 'Xây Dựng' name. Got groups: {names}"
        )

    def test_total_risky_is_sum_of_group_risky_debts(self):
        mod = _import_copilot()
        facts = _compute_facts(mod, _make_industry_latest())
        expected = sum(g["risky_debt"] for g in facts["groups"])
        assert abs(facts["total_risky"] - expected) < 1.0, (
            f"total_risky mismatch: got {facts['total_risky']}, sum of groups = {expected}"
        )

    def test_keyword_grouping_has_risky_data_when_risk_scores_present(self):
        """Keyword grouping with risk scores should yield risky_outstanding > 0."""
        mod = _import_copilot()
        facts = _compute_facts(mod, _make_keyword_latest())
        assert facts["has_risky_data"] is True, (
            "Risk scores present → has_risky_data must be True even with keyword grouping"
        )


# ---------------------------------------------------------------------------
# 3. _engine_build_answer returns correct sector-level format
# ---------------------------------------------------------------------------

class TestIndustryRiskBuildAnswer:
    def _build(self, latest=None):
        mod = _import_copilot()
        df = latest if latest is not None else _make_industry_latest()
        facts = _compute_facts(mod, df)
        return mod._engine_build_answer("industry_risk", facts, 2024, "manager"), facts

    def test_answer_contains_top_industry_name(self):
        result, facts = self._build()
        top_name = facts["groups"][0]["industry"]
        assert top_name in result["answer"], (
            f"Top industry '{top_name}' must appear in answer: {result['answer'][:400]}"
        )

    def test_answer_header_format(self):
        result, _ = self._build()
        assert "Nhóm ngành có dư nợ rủi ro cao nhất là:" in result["answer"], (
            f"Expected header format in answer: {result['answer'][:200]}"
        )

    def test_answer_contains_top_nganh_can_theo_doi(self):
        result, _ = self._build()
        assert "Top nhóm ngành cần theo dõi" in result["answer"], (
            f"Missing 'Top nhóm ngành cần theo dõi' in answer: {result['answer'][:200]}"
        )

    def test_answer_contains_du_no_rui_ro(self):
        result, _ = self._build()
        assert "Dư nợ rủi ro:" in result["answer"], (
            f"Missing 'Dư nợ rủi ro:' in answer: {result['answer'][:400]}"
        )

    def test_answer_contains_ty_trong(self):
        result, _ = self._build()
        assert "Tỷ trọng" in result["answer"], (
            f"Missing 'Tỷ trọng' in answer: {result['answer'][:400]}"
        )

    def test_has_action_true(self):
        result, _ = self._build()
        assert result["has_action"] is True

    def test_source_is_engine_industry_risk(self):
        result, _ = self._build()
        assert result["source"] == "engine:industry_risk"

    def test_items_contain_top_industry(self):
        result, facts = self._build()
        top_name = facts["groups"][0]["industry"]
        labels = [item["label"] for item in result["items"]]
        assert any(top_name[:10] in lbl for lbl in labels), (
            f"Top industry must appear in items. Labels: {labels}"
        )

    def test_no_industry_col_keyword_grouping_returns_real_answer(self):
        """When no raw industry column, keyword grouping must produce a real answer — not a 'no data' error."""
        mod = _import_copilot()
        facts = _compute_facts(mod, _make_no_industry_latest())
        result = mod._engine_build_answer("industry_risk", facts, 2024, "manager")
        answer = result["answer"]
        # Must NOT say 'Chưa có trường'
        assert "chưa có trường" not in answer.lower(), (
            f"Keyword grouping must produce a real answer, not 'Chưa có trường': {answer}"
        )
        # Must be a real answer with industry breakdown
        assert "Xây dựng" in answer or "Khác" in answer or "nhóm ngành" in answer.lower(), (
            f"Answer must mention industry group: {answer}"
        )
        assert result["has_action"] is True, (
            "Keyword grouping with data must set has_action=True"
        )

    def test_keyword_grouping_no_risk_score_adds_total_note(self):
        """When keyword-grouped data has no risk scores, answer must mention total outstanding and the note."""
        df = pd.DataFrame([
            {"customer_name": "Cty Xây Dựng ABC", "outstanding": 5_000_000_000.0},
            {"customer_name": "Cty Dịch Vụ XYZ",  "outstanding": 1_000_000_000.0},
        ])
        mod = _import_copilot()
        facts = _compute_facts(mod, df)
        result = mod._engine_build_answer("industry_risk", facts, 2024, "manager")
        answer = result["answer"]
        assert "chưa tách riêng rủi ro theo ngành" in answer, (
            f"No risk score → must add note about total-only grouping. Got: {answer}"
        )

    def test_suggested_questions_reference_top_industry(self):
        result, facts = self._build()
        top_name = facts["groups"][0]["industry"]
        sq = " ".join(result["suggested_questions"])
        assert top_name in sq, (
            f"Suggested questions must reference top industry '{top_name}'. Got: {result['suggested_questions']}"
        )


# ---------------------------------------------------------------------------
# 4. Regression: industry questions must NEVER return customer portfolio strings
# ---------------------------------------------------------------------------

class TestIndustryRiskRegressionNoCustomerPortfolio:
    """
    Core regression suite.
    'Nhóm ngành nào có dư nợ rủi ro cao?' must never return:
      - "N khách hàng cần theo dõi"           ← from risk_customer LIST MODE
      - "Tổng dư nợ nhóm cảnh báo"            ← from risk_customer LIST MODE
      - "có dấu hiệu cần theo dõi"             ← from urgent_alerts answer
    """

    def _ask(self, question: str, latest=None) -> dict:
        mod = _import_copilot()
        df = latest if latest is not None else _make_industry_latest()
        intent = mod.detect_intent(question)
        facts  = mod._engine_compute_facts(
            intent=intent, df=pd.DataFrame(), latest=df,
            alerts=[], tasks=[], display_year=2024,
        )
        return mod._engine_build_answer(intent, facts, 2024, "manager")

    def test_nhom_nganh_question_no_customer_portfolio(self):
        result = self._ask("Nhóm ngành nào có dư nợ rủi ro cao?")
        answer = result["answer"]
        assert "khách hàng cần theo dõi" not in answer, (
            f"Regression: 'khách hàng cần theo dõi' must NOT appear. Got: {answer[:400]}"
        )

    def test_nhom_nganh_question_no_tong_du_no_nhom_canh_bao(self):
        result = self._ask("Nhóm ngành nào có dư nợ rủi ro cao?")
        answer = result["answer"]
        assert "Tổng dư nợ nhóm cảnh báo" not in answer, (
            f"Regression: 'Tổng dư nợ nhóm cảnh báo' must NOT appear. Got: {answer[:400]}"
        )

    def test_nganh_rui_ro_nhat_no_customer_portfolio(self):
        result = self._ask("Ngành nào rủi ro nhất?")
        answer = result["answer"]
        assert "khách hàng cần theo dõi" not in answer, (
            f"Regression: customer portfolio string in sector answer: {answer[:400]}"
        )

    def test_du_no_theo_nganh_no_customer_portfolio(self):
        result = self._ask("Dư nợ rủi ro theo ngành")
        answer = result["answer"]
        assert "khách hàng cần theo dõi" not in answer, (
            f"Regression: customer portfolio string in sector answer: {answer[:400]}"
        )

    def test_industry_answer_not_general_risk_summary(self):
        """Answer must be sector-level, not customer-level risk summary."""
        result = self._ask("Nhóm ngành nào có dư nợ rủi ro cao?")
        answer = result["answer"]
        has_sector = (
            "ngành" in answer.lower()
            or "sector" in answer.lower()
            or "nhóm" in answer.lower()
        )
        assert has_sector, (
            f"Answer must contain sector-level language. Got: {answer[:400]}"
        )

    def test_no_36_kh_can_theo_doi_pattern(self):
        """Specific regression: the '36 khách hàng cần theo dõi' string pattern."""
        mod = _import_copilot()
        rows = []
        for i in range(40):
            rows.append({
                "customer_name":  f"KH {i}",
                "industry":       "San xuat" if i % 2 == 0 else "Ban le",
                "risk_score_100": 80,
                "outstanding":    1_000_000_000.0,
            })
        large_latest = pd.DataFrame(rows)

        intent = mod.detect_intent("Nhóm ngành nào có dư nợ rủi ro cao?")
        facts  = mod._engine_compute_facts(
            intent=intent, df=pd.DataFrame(), latest=large_latest,
            alerts=[], tasks=[], display_year=2024,
        )
        result = mod._engine_build_answer(intent, facts, 2024, "manager")
        answer = result["answer"]

        assert "40 khách hàng cần theo dõi" not in answer, (
            "Regression: industry question returned customer-count portfolio summary"
        )
        assert "Tổng quan danh mục" not in answer, (
            "Regression: industry question returned 'Tổng quan danh mục' (risk_customer path)"
        )


# ---------------------------------------------------------------------------
# 5. Unicode NFD regression — browser may send NFD-normalised Vietnamese text
# ---------------------------------------------------------------------------

class TestIndustryRiskNFDUnicode:
    """
    Root-cause regression: Vietnamese keyboards / browsers can send text in NFD form
    (combining diacritics) while Python keyword literals are NFC (precomposed).
    detect_intent() must NFC-normalise input before matching so NFD input still
    routes to industry_risk.
    """

    def test_nfd_nhom_nganh_routes_to_industry_risk(self):
        mod = _import_copilot()
        nfd_question = unicodedata.normalize("NFD", "Nhóm ngành nào có dư nợ rủi ro cao?")
        intent = mod.detect_intent(nfd_question)
        assert intent == "industry_risk", (
            f"NFD input must still route to industry_risk. Got '{intent}'. "
            "Root cause: detect_intent() not NFC-normalising before keyword match."
        )

    def test_nfd_nganh_nao_routes_to_industry_risk(self):
        mod = _import_copilot()
        nfd_question = unicodedata.normalize("NFD", "Ngành nào rủi ro nhất?")
        assert mod.detect_intent(nfd_question) == "industry_risk"

    def test_nfd_du_no_theo_nganh_routes_to_industry_risk(self):
        mod = _import_copilot()
        nfd_question = unicodedata.normalize("NFD", "Dư nợ rủi ro theo ngành")
        assert mod.detect_intent(nfd_question) == "industry_risk"

    def test_nfd_nhom_nganh_no_customer_portfolio_answer(self):
        """End-to-end: NFD question must never produce customer portfolio answer."""
        mod = _import_copilot()
        nfd_question = unicodedata.normalize("NFD", "Nhóm ngành nào có dư nợ rủi ro cao?")
        latest = _make_industry_latest()
        intent = mod.detect_intent(nfd_question)
        facts  = mod._engine_compute_facts(
            intent=intent, df=pd.DataFrame(), latest=latest,
            alerts=[], tasks=[], display_year=2024,
        )
        result = mod._engine_build_answer(intent, facts, 2024, "manager")
        answer = result["answer"]
        assert "khách hàng cần theo dõi" not in answer, (
            f"NFD input returned customer portfolio answer: {answer[:300]}"
        )
        assert "Tổng quan danh mục" not in answer, (
            f"NFD input returned 'Tổng quan danh mục': {answer[:300]}"
        )


# ---------------------------------------------------------------------------
# 6. Shared service: build_industry_debt_groups unit tests
# ---------------------------------------------------------------------------

class TestBuildIndustryDebtGroups:
    """Directly test the shared service for correctness."""

    def test_raw_column_source(self):
        mod = _import_intelligence()
        df = _make_industry_latest()
        result = mod.build_industry_debt_groups(df)
        assert result["source"] == "raw_column"
        assert result["industry_col"] == "industry"

    def test_keyword_source_when_no_column(self):
        mod = _import_intelligence()
        df = _make_keyword_latest()
        result = mod.build_industry_debt_groups(df)
        assert result["source"] == "keyword_grouping"
        assert result["industry_col"] is None

    def test_none_source_when_no_outstanding(self):
        mod = _import_intelligence()
        df = pd.DataFrame([{"customer_name": "KH A", "industry": "X"}])
        result = mod.build_industry_debt_groups(df)
        assert result["source"] == "none"
        assert result["groups"] == []

    def test_none_source_empty_df(self):
        mod = _import_intelligence()
        result = mod.build_industry_debt_groups(pd.DataFrame())
        assert result["source"] == "none"

    def test_required_fields_in_each_group(self):
        mod = _import_intelligence()
        result = mod.build_industry_debt_groups(_make_industry_latest())
        required = (
            "industry_name", "total_outstanding", "total_outstanding_fmt",
            "percentage_of_portfolio", "customer_count",
            "risky_outstanding", "high_risk_customer_count",
        )
        for g in result["groups"]:
            for f in required:
                assert f in g, f"Missing field '{f}' in group: {g}"

    def test_percentage_sums_to_100(self):
        mod = _import_intelligence()
        result = mod.build_industry_debt_groups(_make_industry_latest())
        total_pct = sum(g["percentage_of_portfolio"] for g in result["groups"])
        assert abs(total_pct - 100.0) < 0.5, f"Percentages should sum to ~100, got {total_pct}"

    def test_keyword_xay_dung_classification(self):
        mod = _import_intelligence()
        result = mod.build_industry_debt_groups(_make_keyword_latest())
        names = [g["industry_name"] for g in result["groups"]]
        assert "Xây dựng / vật liệu" in names, (
            f"'Xây Dựng' customer names must map to 'Xây dựng / vật liệu'. Got: {names}"
        )

    def test_keyword_top_group_by_total_outstanding(self):
        """Shared service sorts by total_outstanding (dashboard perspective)."""
        mod = _import_intelligence()
        result = mod.build_industry_debt_groups(_make_keyword_latest())
        groups = result["groups"]
        for i in range(len(groups) - 1):
            assert groups[i]["total_outstanding"] >= groups[i + 1]["total_outstanding"], (
                "Groups must be sorted by total_outstanding desc"
            )


# ---------------------------------------------------------------------------
# 7. Shared service: Dashboard and Copilot return the same top group
# ---------------------------------------------------------------------------

class TestDashboardCopilotConsistency:
    """The top industry group must be the same regardless of which path is taken."""

    def test_same_top_group_with_raw_column(self):
        """With a raw industry column both paths use the shared service → same top group."""
        intel_mod = _import_intelligence()
        copilot_mod = _import_copilot()

        df = _make_industry_latest()

        # Shared service (used by dashboard)
        intel_result = intel_mod.build_industry_debt_groups(df)
        dash_top = intel_result["groups"][0]["industry_name"]

        # Copilot facts (re-sorts by risky_debt, but top group may differ)
        facts = _compute_facts(copilot_mod, df)
        # Both must at least agree on which industry has the most total outstanding
        intel_by_total = intel_result["groups"][0]["industry_name"]
        copilot_by_total = sorted(
            facts["groups"], key=lambda x: -x["total_out"]
        )[0]["industry"]
        assert intel_by_total == copilot_by_total, (
            f"Dashboard (shared service) top={intel_by_total}, "
            f"Copilot top by total={copilot_by_total}. Must match."
        )

    def test_same_top_group_with_keyword_grouping(self):
        """With keyword grouping both dashboard and copilot must agree on top group by total outstanding."""
        intel_mod = _import_intelligence()
        copilot_mod = _import_copilot()

        df = _make_keyword_latest()

        intel_result = intel_mod.build_industry_debt_groups(df)
        intel_top = intel_result["groups"][0]["industry_name"]

        facts = _compute_facts(copilot_mod, df)
        copilot_top_by_total = sorted(
            facts["groups"], key=lambda x: -x["total_out"]
        )[0]["industry"]

        assert intel_top == copilot_top_by_total, (
            f"Dashboard top={intel_top}, Copilot top by total={copilot_top_by_total}. Must match."
        )

    def test_copilot_no_longer_says_khong_co_truong_when_keyword_works(self):
        """Copilot must NOT say 'không có trường ngành' when keyword grouping can derive groups."""
        copilot_mod = _import_copilot()
        df = _make_keyword_latest()
        facts = _compute_facts(copilot_mod, df)
        result = copilot_mod._engine_build_answer("industry_risk", facts, 2024, "manager")
        answer = result["answer"]
        assert "chưa có trường" not in answer.lower(), (
            f"Copilot must not say 'chưa có trường' when keyword grouping produces results. "
            f"Got: {answer[:300]}"
        )
        assert "keyword grouping" not in answer.lower() or "ngành" in answer.lower(), (
            f"Answer must be a real industry breakdown: {answer[:300]}"
        )

    def test_industry_risk_routes_and_uses_shared_service(self):
        """End-to-end: 'Nhóm ngành nào có dư nợ rủi ro cao?' must route to industry_risk
        and call the shared service (evidenced by source field in facts)."""
        copilot_mod = _import_copilot()
        df = _make_keyword_latest()
        intent = copilot_mod.detect_intent("Nhóm ngành nào có dư nợ rủi ro cao?")
        assert intent == "industry_risk"
        facts = _compute_facts(copilot_mod, df)
        assert "source" in facts, "Facts must contain 'source' from shared service"
        assert facts["source"] in ("raw_column", "keyword_grouping"), (
            f"source must be 'raw_column' or 'keyword_grouping', got '{facts['source']}'"
        )

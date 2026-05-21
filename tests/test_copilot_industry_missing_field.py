"""
tests/test_copilot_industry_missing_field.py

When the mart data has no industry/segment column, the industry_risk intent
must NOT say "Không có dữ liệu để phân tích" and discard all information.

Instead it must:
  - Explain that the industry field is missing
  - Fall back to customer-level risk data
  - NOT say "Không có dữ liệu ngành để phân tích." as its entire answer
    when topRisk customers with score ≥70 exist

The second guard: when an industry column IS present, the old behaviour
(grouped answer) must still work.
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


def _run_engine(mod, intent: str, latest: pd.DataFrame):
    facts = mod._engine_compute_facts(
        intent=intent,
        df=pd.DataFrame(),
        latest=latest,
        alerts=[],
        tasks=[],
        display_year=2025,
    )
    return mod._engine_build_answer(intent, facts, 2025, "manager")


def _run_answer_with_facts(mod, intent: str, facts: dict):
    """Bypass _engine_compute_facts and call _engine_build_answer directly."""
    return mod._engine_build_answer(intent, facts, 2025, "manager")


# ── Fixtures ──────────────────────────────────────────────────────────────────

def _make_no_industry_latest(n: int = 5, score: int = 72) -> pd.DataFrame:
    """Mart data without any industry/segment column."""
    rows = []
    for i in range(n):
        rows.append({
            "customer_id":    f"C{i:03d}",
            "customer_name":  f"Công Ty {i}",
            "risk_score_100": score + i,
            "outstanding":    (n - i) * 1_000_000_000.0,
            "risk_probability": 0.70 + i * 0.02,
        })
    return pd.DataFrame(rows)


def _make_industry_latest(n: int = 8, score: int = 72) -> pd.DataFrame:
    """Mart data WITH an industry column."""
    industries = ["Thương mại", "Sản xuất", "Dịch vụ", "Xây dựng"]
    rows = []
    for i in range(n):
        rows.append({
            "customer_id":    f"C{i:03d}",
            "customer_name":  f"Công Ty {i}",
            "risk_score_100": score + i,
            "outstanding":    (n - i) * 800_000_000.0,
            "risk_probability": 0.70,
            "industry":       industries[i % len(industries)],
        })
    return pd.DataFrame(rows)


# ── helpers for crafting direct-facts scenarios ───────────────────────────────

def _make_no_industry_facts(mod, n=5, score=72) -> dict:
    """Simulate facts where _build_industry_groups found no industry col (source='none')."""
    latest = _make_no_industry_latest(n=n, score=score)
    high_risk_list = mod.get_high_risk_customer_list(latest, top_n=5)
    risk_col = mod._resolve_risk_score_col(latest, context="collection")
    risky_debt = (
        float(latest.loc[latest[risk_col] >= 70, "outstanding"].sum())
        if risk_col else 0.0
    )
    return {
        "source":          "none",
        "industry_col":    None,
        "groups":          [],
        "total_risky":     risky_debt,
        "total_risky_fmt": mod._fmt_bn(risky_debt),
        "total_portfolio": 0.0,
        "has_risky_data":  False,
        "high_risk_count": len(high_risk_list),
        "high_risk_list":  high_risk_list,
        "risky_debt":      risky_debt,
        "risky_debt_fmt":  mod._fmt_bn(risky_debt),
    }


# ── 1. No industry column (source="none") — explain, fallback to customer data ─

class TestIndustryMissingFieldFallback:
    """Tests the code path triggered when _build_industry_groups returns source='none'.

    This happens when industry_intelligence is not available (ImportError fallback)
    or when the data has no keyword-groupable fields at all.
    We test _engine_build_answer directly with pre-computed source='none' facts.
    """

    def test_answer_is_not_bare_no_data(self):
        """Engine must not return the bare 'Không có dữ liệu ngành' when customers exist."""
        mod = _import_copilot()
        facts = _make_no_industry_facts(mod, n=5, score=72)
        result = _run_answer_with_facts(mod, "industry_risk", facts)
        answer = result.get("answer", "")
        assert answer != "Không có dữ liệu ngành để phân tích.", (
            "Engine must not return the bare no-data message when customers with ≥70 score exist"
        )

    def test_answer_explains_missing_industry_field(self):
        mod = _import_copilot()
        facts = _make_no_industry_facts(mod, n=5, score=72)
        result = _run_answer_with_facts(mod, "industry_risk", facts)
        answer = result.get("answer", "")
        assert "ngành" in answer.lower() or "industry" in answer.lower(), (
            "Answer must mention that the industry/ngành field is missing"
        )
        assert len(answer.strip()) > 50

    def test_answer_includes_customer_risk_data(self):
        """Answer must still include customer-level data when industry is absent."""
        mod = _import_copilot()
        facts = _make_no_industry_facts(mod, n=5, score=72)
        result = _run_answer_with_facts(mod, "industry_risk", facts)
        answer = result.get("answer", "")
        has_customer_data = (
            any(f"Công Ty {i}" in answer for i in range(5))
            or "khách hàng" in answer.lower()
            or "KH" in answer
            or "tỷ" in answer
        )
        assert has_customer_data, (
            f"Answer must include customer-level data when industry is absent. "
            f"Got: {answer[:300]}"
        )

    def test_has_action_true_when_customers_exist(self):
        mod = _import_copilot()
        facts = _make_no_industry_facts(mod, n=5, score=72)
        result = _run_answer_with_facts(mod, "industry_risk", facts)
        assert result.get("has_action") is True

    def test_suggested_questions_not_empty(self):
        mod = _import_copilot()
        facts = _make_no_industry_facts(mod, n=5, score=72)
        result = _run_answer_with_facts(mod, "industry_risk", facts)
        assert len(result.get("suggested_questions", [])) > 0

    def test_source_reflects_no_industry_col(self):
        mod = _import_copilot()
        facts = _make_no_industry_facts(mod, n=5, score=72)
        result = _run_answer_with_facts(mod, "industry_risk", facts)
        assert "no_industry_col" in result.get("source", ""), (
            f"Source must signal no_industry_col. Got: {result.get('source')}"
        )

    def test_no_customers_returns_graceful(self):
        """Even with source='none' and no customers, must not raise."""
        mod = _import_copilot()
        facts = {
            "source": "none", "industry_col": None, "groups": [],
            "total_risky": 0.0, "total_risky_fmt": "0", "total_portfolio": 0.0,
            "has_risky_data": False, "high_risk_count": 0, "high_risk_list": [],
            "risky_debt": 0.0, "risky_debt_fmt": "0",
        }
        result = _run_answer_with_facts(mod, "industry_risk", facts)
        assert isinstance(result, dict)
        assert "answer" in result

    def test_engine_full_path_no_crash(self):
        """End-to-end engine path must not crash for no-industry data."""
        mod = _import_copilot()
        result = _run_engine(mod, "industry_risk", pd.DataFrame())
        assert isinstance(result, dict)
        assert "answer" in result


# ── 2. Industry column present — grouped answer still works ──────────────────

class TestIndustryColumnPresentWorksAsExpected:
    def test_grouped_answer_returned_when_industry_col_exists(self):
        mod = _import_copilot()
        latest = _make_industry_latest()
        result = _run_engine(mod, "industry_risk", latest)
        answer = result.get("answer", "")
        # Should NOT say "chưa có trường ngành"
        assert "chưa có trường ngành" not in answer.lower(), (
            "When industry col exists, must not say field is missing"
        )
        # Should include at least one industry name
        assert any(ind in answer for ind in ["Thương mại", "Sản xuất", "Dịch vụ", "Xây dựng"]), (
            "Answer must include industry group names when column exists"
        )

    def test_source_is_engine_industry_risk(self):
        mod = _import_copilot()
        latest = _make_industry_latest()
        result = _run_engine(mod, "industry_risk", latest)
        assert result.get("source", "").startswith("engine:industry_risk")


# ── 3. Intent routing: "Nhóm ngành nào..." → industry_risk ───────────────────

class TestIndustryIntentRouting:
    @pytest.mark.parametrize("q", [
        "Nhóm ngành nào có dư nợ rủi ro cao?",
        "ngành nào đang có rủi ro cao nhất?",
        "phân tích rủi ro theo ngành",
    ])
    def test_industry_question_routes_to_industry_risk(self, q):
        mod = _import_copilot()
        intent = mod.detect_intent(q)
        assert intent == "industry_risk", (
            f"Question {q!r} must route to industry_risk, got {intent!r}"
        )

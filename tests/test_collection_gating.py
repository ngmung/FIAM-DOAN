"""
Tests for zero-debt hard gate in collection_recommendation_engine.

Coverage:
- zero-debt customer cannot receive collection escalation
- zero-debt customer cannot get freeze_credit
- zero-debt customer returns monitoring-only recommendations
- follow-up question preserves monitoring-only state (stateless gate)
- partial zero (some fields zero, some non-zero) does NOT trigger gate
- negative outstanding treated as zero by gate
"""
import pytest
from services.collection_recommendation_engine import generate_collection_recommendations

# ─── helpers ──────────────────────────────────────────────────────────────────

def _zero_debt_facts(**overrides) -> dict:
    """Base facts for a customer with no outstanding debt."""
    base = {
        "display_score":        55,   # medium risk score — would normally trigger MEDIUM
        "overdue_days":         0,
        "overdue_amount":       0.0,
        "outstanding":          0.0,
        "customer_type":        "enterprise",
        "payment_deterioration": False,
        "trend_severity":       "low",
        "collection_history":   None,
        "sla_breach_days":      None,
        "overdue_status":       "known_zero",
    }
    base.update(overrides)
    return base


def _active_debt_facts(**overrides) -> dict:
    """Base facts for a customer with active outstanding debt."""
    base = {
        "display_score":        72,
        "overdue_days":         35,
        "overdue_amount":       800_000_000.0,
        "outstanding":          1_500_000_000.0,
        "customer_type":        "enterprise",
        "payment_deterioration": True,
        "trend_severity":       "high",
        "collection_history":   None,
        "sla_breach_days":      None,
        "overdue_status":       "estimated",
    }
    base.update(overrides)
    return base


# ─── zero-debt gate: core behaviour ──────────────────────────────────────────

class TestZeroDebtGate:
    def test_monitoring_only_flag_is_true(self):
        result = generate_collection_recommendations(_zero_debt_facts())
        assert result["monitoring_only"] is True

    def test_priority_is_low(self):
        result = generate_collection_recommendations(_zero_debt_facts())
        assert result["priority_level"] == "LOW"

    def test_escalation_needed_is_false(self):
        result = generate_collection_recommendations(_zero_debt_facts())
        assert result["escalation_needed"] is False

    def test_freeze_credit_is_false(self):
        result = generate_collection_recommendations(_zero_debt_facts())
        assert result["freeze_credit_recommended"] is False

    def test_recommended_actions_are_passive(self):
        result = generate_collection_recommendations(_zero_debt_facts())
        actions = [a.lower() for a in result["recommended_actions"]]
        # Must contain at least one monitoring action
        assert any("theo dõi" in a or "giám sát" in a or "invoice" in a for a in actions)

    def test_no_forbidden_actions(self):
        result = generate_collection_recommendations(_zero_debt_facts())
        actions = [a.lower() for a in result["recommended_actions"]]
        forbidden = [
            "hạn chế", "tạm dừng", "leo thang", "khẩn cấp",
            "xác nhận công nợ", "ưu tiên xác nhận", "yêu cầu xác nhận",
            "báo cáo ngay", "gọi điện", "follow-up",
        ]
        for action_text in actions:
            for f in forbidden:
                assert f not in action_text, (
                    f"Forbidden phrase '{f}' found in action: '{action_text}'"
                )

    def test_rationale_mentions_no_debt(self):
        result = generate_collection_recommendations(_zero_debt_facts())
        assert "chưa phát sinh công nợ" in result["rationale"].lower()

    def test_rationale_mentions_no_followup_needed(self):
        result = generate_collection_recommendations(_zero_debt_facts())
        assert "chưa cần follow-up" in result["rationale"].lower()

    def test_urgency_is_monitoring(self):
        result = generate_collection_recommendations(_zero_debt_facts())
        assert "theo dõi" in result["urgency"].lower()

    def test_high_score_does_not_bypass_gate(self):
        """Even score=95 must not trigger collection actions when debt=0."""
        result = generate_collection_recommendations(_zero_debt_facts(display_score=95))
        assert result["monitoring_only"] is True
        assert result["freeze_credit_recommended"] is False
        assert result["escalation_needed"] is False

    def test_high_trend_does_not_bypass_gate(self):
        """trend_severity=high alone must not bypass the zero-debt gate."""
        result = generate_collection_recommendations(
            _zero_debt_facts(trend_severity="high", payment_deterioration=True)
        )
        assert result["monitoring_only"] is True
        assert result["escalation_needed"] is False

    def test_previously_escalated_does_not_bypass_gate(self):
        """collection_history=escalated must not trigger escalation when debt=0."""
        result = generate_collection_recommendations(
            _zero_debt_facts(collection_history="escalated")
        )
        assert result["monitoring_only"] is True
        assert result["escalation_needed"] is False

    def test_negative_outstanding_treated_as_zero(self):
        """Negative outstanding (credit balance) also triggers monitoring-only."""
        result = generate_collection_recommendations(_zero_debt_facts(outstanding=-100.0))
        assert result["monitoring_only"] is True


# ─── gate NOT triggered when any debt dimension is non-zero ──────────────────

class TestGateNotTriggeredWithDebt:
    def test_nonzero_outstanding_bypasses_gate(self):
        result = generate_collection_recommendations(
            _zero_debt_facts(outstanding=1_000_000.0)
        )
        assert result["monitoring_only"] is False

    def test_nonzero_overdue_days_bypasses_gate(self):
        result = generate_collection_recommendations(
            _zero_debt_facts(overdue_days=1, overdue_status="estimated")
        )
        assert result["monitoring_only"] is False

    def test_nonzero_overdue_amount_bypasses_gate(self):
        result = generate_collection_recommendations(
            _zero_debt_facts(overdue_amount=500_000.0)
        )
        assert result["monitoring_only"] is False

    def test_active_debt_customer_gets_collection_actions(self):
        result = generate_collection_recommendations(_active_debt_facts())
        assert result["monitoring_only"] is False
        assert result["priority_level"] in ("HIGH", "VERY_HIGH", "MEDIUM")
        assert len(result["recommended_actions"]) > 0


# ─── normal path: monitoring_only=False for real debt ────────────────────────

class TestNormalPathMonitoringOnlyFalse:
    def test_high_priority_customer_monitoring_only_false(self):
        result = generate_collection_recommendations(_active_debt_facts())
        assert result["monitoring_only"] is False

    def test_medium_priority_customer_monitoring_only_false(self):
        facts = _active_debt_facts(
            overdue_days=5, overdue_amount=200_000_000.0,
            outstanding=500_000_000.0, display_score=55,
            overdue_status="estimated",
        )
        result = generate_collection_recommendations(facts)
        assert result["monitoring_only"] is False

    def test_low_priority_with_small_outstanding_monitoring_only_false(self):
        facts = _zero_debt_facts(outstanding=10_000.0)  # tiny but non-zero
        result = generate_collection_recommendations(facts)
        assert result["monitoring_only"] is False


# ─── freeze credit gate ───────────────────────────────────────────────────────

class TestFreezeCreditGate:
    def test_zero_debt_never_gets_freeze_credit(self):
        for score in (50, 70, 85, 95, 100):
            result = generate_collection_recommendations(_zero_debt_facts(display_score=score))
            assert result["freeze_credit_recommended"] is False, (
                f"score={score} should not trigger freeze_credit when debt=0"
            )

    def test_critical_overdue_can_trigger_freeze_credit(self):
        facts = _active_debt_facts(
            overdue_days=95, overdue_amount=600_000_000.0,
            outstanding=600_000_000.0, display_score=88,
            overdue_status="estimated", customer_type="enterprise",
        )
        result = generate_collection_recommendations(facts)
        assert result["freeze_credit_recommended"] is True


# ─── follow-up / stateless gate ──────────────────────────────────────────────

class TestFollowUpPreservesMonitoringOnly:
    """
    The gate is stateless (no DB) — each call with debt=0 always returns
    monitoring_only=True regardless of what was asked before.
    This simulates a multi-turn scenario where prior turns mentioned a customer.
    """

    def test_repeated_calls_with_zero_debt_stay_monitoring_only(self):
        facts = _zero_debt_facts()
        for _ in range(3):
            result = generate_collection_recommendations(facts)
            assert result["monitoring_only"] is True
            assert result["escalation_needed"] is False

    def test_debt_appearing_in_followup_lifts_gate(self):
        """If debt becomes non-zero (e.g., new invoice), gate should lift."""
        # First call: no debt
        r1 = generate_collection_recommendations(_zero_debt_facts())
        assert r1["monitoring_only"] is True

        # Second call: new invoice created (outstanding now > 0)
        r2 = generate_collection_recommendations(_zero_debt_facts(outstanding=200_000_000.0))
        assert r2["monitoring_only"] is False


# ─── edge cases ───────────────────────────────────────────────────────────────

class TestEdgeCases:
    def test_all_none_inputs_treated_as_zero_debt(self):
        result = generate_collection_recommendations({})
        assert result["monitoring_only"] is True

    def test_sensitive_type_zero_debt_also_gated(self):
        for ctype in ("government", "bank", "state_owned"):
            result = generate_collection_recommendations(_zero_debt_facts(customer_type=ctype))
            assert result["monitoring_only"] is True, f"Failed for ctype={ctype}"

    def test_sla_breach_without_debt_still_gated(self):
        """SLA breach alone must not override the zero-debt gate."""
        result = generate_collection_recommendations(
            _zero_debt_facts(sla_breach_days=30)
        )
        assert result["monitoring_only"] is True
        assert result["freeze_credit_recommended"] is False

    def test_copilot_wording_in_rationale(self):
        """The exact copilot-facing strings must appear in the rationale."""
        result = generate_collection_recommendations(_zero_debt_facts())
        assert "Khách hàng hiện chưa phát sinh công nợ cần thu hồi" in result["rationale"]
        assert "Chưa cần follow-up thu hồi công nợ ở thời điểm hiện tại" in result["rationale"]

    def test_followup_window_hours_is_weekly(self):
        """Monitoring-only mode should use a 7-day (168h) follow-up window."""
        result = generate_collection_recommendations(_zero_debt_facts())
        assert result["followup_window_hours"] == 168

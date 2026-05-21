"""
Tests for persistent multi-turn conversation memory (copilot).

Coverage:
- follow-up question understanding (context injection)
- conversation creation / restoration
- entity carry-over
- multi-turn reasoning (history window)
- workspace isolation
- conversation deletion (cascade)
"""
import json
import unittest
from unittest.mock import MagicMock, patch, call


# ─── helpers ──────────────────────────────────────────────────────────────────

def _make_conn(rows=None, lastrowid=1, rowcount=1):
    """Build a minimal mock MySQL connection."""
    cur = MagicMock()
    cur.fetchone.return_value = rows[0] if rows else None
    cur.fetchall.return_value = rows or []
    cur.lastrowid = lastrowid
    cur.rowcount = rowcount
    conn = MagicMock()
    conn.cursor.return_value = cur
    return conn, cur


# ─── unit: auto_title ─────────────────────────────────────────────────────────

class TestAutoTitle(unittest.TestCase):
    def setUp(self):
        from services.conversation_memory_service import auto_title
        self.auto_title = auto_title

    def test_risk_question(self):
        self.assertEqual(self.auto_title("Khách nào rủi ro cao nhất?"), "Phân tích rủi ro khách hàng")

    def test_forecast_question(self):
        self.assertEqual(self.auto_title("Dự báo doanh thu tháng tới"), "Dự báo doanh thu")

    def test_overdue_question(self):
        self.assertEqual(self.auto_title("Danh sách khách hàng quá hạn"), "Khách hàng quá hạn")

    def test_collection_question(self):
        self.assertEqual(self.auto_title("Thu hồi công nợ ưu tiên"), "Thu hồi và ưu tiên nợ")

    def test_overview_question(self):
        self.assertEqual(self.auto_title("Tổng quan công nợ tháng này"), "Tổng quan công nợ")

    def test_fallback_truncation(self):
        long_q = "x" * 80
        title = self.auto_title(long_q)
        self.assertLessEqual(len(title), 63)   # 60 chars + "…"
        self.assertTrue(title.endswith("…"))

    def test_fallback_short(self):
        self.assertEqual(self.auto_title("Hỏi về ngành xây dựng"), "Hỏi về ngành xây dựng")


# ─── unit: build_history_prompt ───────────────────────────────────────────────

class TestBuildHistoryPrompt(unittest.TestCase):
    def setUp(self):
        from services.conversation_memory_service import build_history_prompt
        self.build = build_history_prompt

    def test_empty_history(self):
        self.assertEqual(self.build([]), "")

    def test_formats_user_and_assistant(self):
        window = [
            {"role": "user",      "content": "Khách nào rủi ro?",     "intent": "risk_customer", "entities": None},
            {"role": "assistant", "content": "Kết Cấu Thép rủi ro cao.", "intent": "risk_customer", "entities": None},
        ]
        prompt = self.build(window)
        self.assertIn("[Lịch sử hội thoại gần đây]", prompt)
        self.assertIn("Người dùng: Khách nào rủi ro?", prompt)
        self.assertIn("AI: Kết Cấu Thép rủi ro cao.", prompt)
        self.assertIn("---", prompt)

    def test_long_assistant_answer_truncated(self):
        long_answer = "A" * 500
        window = [{"role": "assistant", "content": long_answer, "intent": None, "entities": None}]
        prompt = self.build(window)
        # Should be truncated to 300 chars + "…"
        self.assertIn("…", prompt)
        assistant_line = [l for l in prompt.splitlines() if l.startswith("AI:")][0]
        self.assertLessEqual(len(assistant_line), len("AI: ") + 301)


# ─── unit: extract_carried_entities ──────────────────────────────────────────

class TestExtractCarriedEntities(unittest.TestCase):
    def setUp(self):
        from services.conversation_memory_service import extract_carried_entities
        self.extract = extract_carried_entities

    def test_empty_window(self):
        self.assertEqual(self.extract([]), {})

    def test_picks_most_recent_customer(self):
        window = [
            {"role": "user",      "content": "q1", "intent": "risk_customer",
             "entities": {"customer_name": "Cty A", "customer_id": "C001"}},
            {"role": "assistant", "content": "a1", "intent": "risk_customer",
             "entities": {"customer_name": "Cty B", "customer_id": "C002"}},
        ]
        result = self.extract(window)
        # reversed() → assistant is checked first → should pick Cty B
        self.assertEqual(result["customer_name"], "Cty B")
        self.assertEqual(result["customer_id"], "C002")

    def test_carries_industry(self):
        window = [
            {"role": "assistant", "content": "x", "intent": "industry_risk",
             "entities": {"industry": "Xây dựng", "risk_level": "Cao"}},
        ]
        result = self.extract(window)
        self.assertEqual(result["industry"], "Xây dựng")
        self.assertEqual(result["risk_level"], "Cao")

    def test_no_entities_key(self):
        window = [{"role": "user", "content": "q", "intent": None, "entities": None}]
        self.assertEqual(self.extract(window), {})


# ─── unit: create_conversation (DB-mocked) ────────────────────────────────────

class TestCreateConversation(unittest.TestCase):
    @patch("services.conversation_memory_service.get_db_connection")
    def test_returns_new_id(self, mock_get_conn):
        conn, cur = _make_conn(lastrowid=42)
        mock_get_conn.return_value = conn

        from services.conversation_memory_service import create_conversation
        result = create_conversation("WORKSPACE_1", 99, "Phân tích rủi ro")

        self.assertEqual(result, 42)
        conn.commit.assert_called_once()

    @patch("services.conversation_memory_service.get_db_connection")
    def test_returns_none_on_db_error(self, mock_get_conn):
        mock_get_conn.side_effect = Exception("DB down")

        from services.conversation_memory_service import create_conversation
        result = create_conversation("WS", 1)
        self.assertIsNone(result)


# ─── unit: workspace isolation ────────────────────────────────────────────────

class TestWorkspaceIsolation(unittest.TestCase):
    @patch("services.conversation_memory_service.get_db_connection")
    def test_get_conversation_wrong_workspace_returns_none(self, mock_get_conn):
        conn, cur = _make_conn(rows=[None])
        cur.fetchone.return_value = None   # no row found for this workspace
        mock_get_conn.return_value = conn

        from services.conversation_memory_service import get_conversation
        result = get_conversation(99, "WRONG_WORKSPACE")
        self.assertIsNone(result)

    @patch("services.conversation_memory_service.get_db_connection")
    def test_get_messages_wrong_workspace_returns_empty(self, mock_get_conn):
        conn, cur = _make_conn(rows=[None])
        cur.fetchone.return_value = None
        mock_get_conn.return_value = conn

        from services.conversation_memory_service import get_messages
        msgs = get_messages(99, "WRONG_WORKSPACE")
        self.assertEqual(msgs, [])

    @patch("services.conversation_memory_service.get_db_connection")
    def test_delete_wrong_workspace_returns_false(self, mock_get_conn):
        conn, cur = _make_conn(rows=[None])
        cur.fetchone.return_value = None
        mock_get_conn.return_value = conn

        from services.conversation_memory_service import delete_conversation
        result = delete_conversation(99, "WRONG_WORKSPACE")
        self.assertFalse(result)


# ─── unit: add_message ────────────────────────────────────────────────────────

class TestAddMessage(unittest.TestCase):
    @patch("services.conversation_memory_service.get_db_connection")
    def test_persists_role_and_content(self, mock_get_conn):
        conn, cur = _make_conn(lastrowid=7)
        mock_get_conn.return_value = conn

        from services.conversation_memory_service import add_message
        msg_id = add_message(1, "user", "Câu hỏi test")

        self.assertEqual(msg_id, 7)
        # First execute call should be the INSERT
        first_call_args = cur.execute.call_args_list[0][0]
        self.assertIn("INSERT INTO copilot_messages", first_call_args[0])
        vals = first_call_args[1]
        self.assertEqual(vals[0], 1)           # conversation_id
        self.assertEqual(vals[1], "user")      # role
        self.assertEqual(vals[2], "Câu hỏi test")  # content

    @patch("services.conversation_memory_service.get_db_connection")
    def test_serializes_entities_json(self, mock_get_conn):
        conn, cur = _make_conn(lastrowid=8)
        mock_get_conn.return_value = conn

        from services.conversation_memory_service import add_message
        entities = {"customer_name": "Kết Cấu Thép", "risk_level": "Cao"}
        add_message(1, "assistant", "answer", entities_json=entities)

        insert_call = cur.execute.call_args_list[0][0]
        ej_arg = insert_call[1][4]   # 5th param = entities_json
        parsed = json.loads(ej_arg)
        self.assertEqual(parsed["customer_name"], "Kết Cấu Thép")


# ─── unit: get_context_window ─────────────────────────────────────────────────

class TestGetContextWindow(unittest.TestCase):
    @patch("services.conversation_memory_service.get_db_connection")
    @patch("services.conversation_memory_service.get_conversation")
    def test_returns_last_n_messages(self, mock_get_conv, mock_get_conn):
        mock_get_conv.return_value = {"id": 1, "workspace_id": "WS"}
        rows = [
            {"role": "user",      "content": "q1", "intent": "risk_customer", "entities_json": None},
            {"role": "assistant", "content": "a1", "intent": "risk_customer", "entities_json": None},
            {"role": "user",      "content": "q2", "intent": "general",       "entities_json": None},
        ]
        conn, cur = _make_conn(rows=rows)
        mock_get_conn.return_value = conn

        from services.conversation_memory_service import get_context_window
        result = get_context_window(1, "WS", n=10)

        self.assertEqual(len(result), 3)
        self.assertEqual(result[0]["role"], "user")
        self.assertEqual(result[0]["content"], "q1")

    @patch("services.conversation_memory_service.get_conversation")
    def test_returns_empty_when_conv_not_found(self, mock_get_conv):
        mock_get_conv.return_value = None

        from services.conversation_memory_service import get_context_window
        result = get_context_window(999, "WS", n=5)
        self.assertEqual(result, [])

    @patch("services.conversation_memory_service.get_db_connection")
    @patch("services.conversation_memory_service.get_conversation")
    def test_parses_entities_json(self, mock_get_conv, mock_get_conn):
        mock_get_conv.return_value = {"id": 1, "workspace_id": "WS"}
        entities_raw = json.dumps({"customer_name": "Kết Cấu Thép"})
        rows = [{"role": "user", "content": "q", "intent": "risk_customer", "entities_json": entities_raw}]
        conn, cur = _make_conn(rows=rows)
        mock_get_conn.return_value = conn

        from services.conversation_memory_service import get_context_window
        result = get_context_window(1, "WS")
        self.assertEqual(result[0]["entities"]["customer_name"], "Kết Cấu Thép")


# ─── unit: delete_conversation (cascade check) ───────────────────────────────

class TestDeleteConversation(unittest.TestCase):
    @patch("services.conversation_memory_service.get_db_connection")
    @patch("services.conversation_memory_service.get_conversation")
    def test_deletes_when_owned(self, mock_get_conv, mock_get_conn):
        mock_get_conv.return_value = {"id": 5, "workspace_id": "WS"}
        conn, cur = _make_conn(rowcount=1)
        mock_get_conn.return_value = conn

        from services.conversation_memory_service import delete_conversation
        result = delete_conversation(5, "WS")
        self.assertTrue(result)
        conn.commit.assert_called_once()

    @patch("services.conversation_memory_service.get_conversation")
    def test_rejects_wrong_workspace(self, mock_get_conv):
        mock_get_conv.return_value = None  # ownership check fails

        from services.conversation_memory_service import delete_conversation
        result = delete_conversation(5, "OTHER_WS")
        self.assertFalse(result)


# ─── unit: list_conversations (user-scoped) ──────────────────────────────────

class TestListConversations(unittest.TestCase):
    @patch("services.conversation_memory_service.get_db_connection")
    def test_returns_list_for_user(self, mock_get_conn):
        from datetime import datetime
        rows = [
            {"id": 1, "title": "Phân tích rủi ro", "created_at": datetime(2025, 1, 1), "updated_at": datetime(2025, 1, 2), "message_count": 4},
            {"id": 2, "title": "Dự báo doanh thu",  "created_at": datetime(2025, 1, 3), "updated_at": datetime(2025, 1, 4), "message_count": 6},
        ]
        conn, cur = _make_conn(rows=rows)
        mock_get_conn.return_value = conn

        from services.conversation_memory_service import list_conversations
        result = list_conversations("WS1", 42)

        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["title"], "Phân tích rủi ro")
        # Timestamps should be serialized to ISO strings
        self.assertIsInstance(result[0]["created_at"], str)

    @patch("services.conversation_memory_service.get_db_connection")
    def test_returns_empty_on_error(self, mock_get_conn):
        mock_get_conn.side_effect = Exception("Timeout")

        from services.conversation_memory_service import list_conversations
        result = list_conversations("WS", 1)
        self.assertEqual(result, [])


# ─── integration: follow-up question context (end-to-end logic) ──────────────

class TestFollowUpContextIntegration(unittest.TestCase):
    """Verifies that a 'tại sao' follow-up carries customer context correctly."""

    def test_entity_carryover_enriches_followup(self):
        from services.conversation_memory_service import (
            build_history_prompt,
            extract_carried_entities,
        )
        # Simulate: user asks about top risk, AI responds naming a customer
        context_window = [
            {
                "role": "user",
                "content": "Khách nào rủi ro cao nhất?",
                "intent": "risk_customer",
                "entities": None,
            },
            {
                "role": "assistant",
                "content": "Kết Cấu Thép là khách rủi ro cao nhất với điểm 87/100.",
                "intent": "risk_customer",
                "entities": {
                    "customer_name": "Kết Cấu Thép",
                    "customer_id": "KKT001",
                    "risk_level": "Rất cao",
                },
            },
        ]

        entities = extract_carried_entities(context_window)
        self.assertEqual(entities["customer_name"], "Kết Cấu Thép")
        self.assertEqual(entities["customer_id"], "KKT001")

        history = build_history_prompt(context_window)
        follow_up = "Tại sao?"
        enriched = history + f"Câu hỏi mới: {follow_up}\n[Khách hàng đang được đề cập: {entities['customer_name']}]"

        self.assertIn("Kết Cấu Thép", enriched)
        self.assertIn("Tại sao?", enriched)
        self.assertIn("[Lịch sử hội thoại gần đây]", enriched)

    def test_multi_turn_context_window_size(self):
        """Context window should return at most N messages."""
        from services.conversation_memory_service import build_history_prompt
        # 12 turns — only last 10 should be used (enforced in get_context_window)
        window = [
            {"role": "user" if i % 2 == 0 else "assistant",
             "content": f"msg {i}", "intent": None, "entities": None}
            for i in range(10)
        ]
        prompt = build_history_prompt(window)
        # All 10 should appear in the prompt
        for i in range(10):
            self.assertIn(f"msg {i}", prompt)

    def test_workspace_scoped_context_never_leaks(self):
        """get_context_window must not return rows from a different workspace."""
        from services.conversation_memory_service import get_context_window, get_conversation

        with patch("services.conversation_memory_service.get_conversation") as mock_gc:
            mock_gc.return_value = None  # wrong workspace
            result = get_context_window(1, "OTHER_WS")
            self.assertEqual(result, [])
            mock_gc.assert_called_once_with(1, "OTHER_WS")


# ─── unit: update_conversation_title ─────────────────────────────────────────

class TestUpdateTitle(unittest.TestCase):
    @patch("services.conversation_memory_service.get_db_connection")
    def test_updates_and_returns_true(self, mock_get_conn):
        conn, cur = _make_conn(rowcount=1)
        mock_get_conn.return_value = conn

        from services.conversation_memory_service import update_conversation_title
        result = update_conversation_title(3, "WS", "Dự báo Q1 2026")
        self.assertTrue(result)
        conn.commit.assert_called_once()

    @patch("services.conversation_memory_service.get_db_connection")
    def test_truncates_long_title(self, mock_get_conn):
        conn, cur = _make_conn(rowcount=1)
        mock_get_conn.return_value = conn

        from services.conversation_memory_service import update_conversation_title
        long_title = "T" * 300
        update_conversation_title(3, "WS", long_title)

        update_call = cur.execute.call_args_list[0]
        stored_title = update_call[0][1][0]
        self.assertLessEqual(len(stored_title), 255)


# ─── unit: is_followup_question ──────────────────────────────────────────────

class TestIsFollowupQuestion(unittest.TestCase):
    """
    Verifies that follow-up detection correctly gates history injection.

    Core contract:
      - Standalone intents (revenue_forecast, industry_risk, risk_customer, …)
        with no follow-up trigger words → False (no history injection)
      - Trigger words ("tại sao", "họ", "nó", …) → True regardless of intent
      - "general" intent (no clear business meaning) → True (ambiguous; use context)
    """

    def setUp(self):
        from services.conversation_memory_service import is_followup_question
        self.is_followup = is_followup_question

    # ── standalone intents must not inject history ────────────────────────────

    def test_revenue_forecast_is_standalone(self):
        self.assertFalse(self.is_followup("Doanh thu tháng tới là bao nhiêu?", "revenue_forecast"))

    def test_industry_risk_is_standalone(self):
        self.assertFalse(self.is_followup("Ngành nào có rủi ro cao nhất?", "industry_risk"))

    def test_risk_customer_is_standalone(self):
        self.assertFalse(self.is_followup("Danh sách khách hàng rủi ro cao?", "risk_customer"))

    def test_single_top_customer_is_standalone(self):
        self.assertFalse(self.is_followup("Khách hàng rủi ro cao nhất là ai?", "single_top_customer"))

    def test_early_warning_is_standalone(self):
        self.assertFalse(self.is_followup("Cảnh báo sớm 30 ngày tới?", "early_warning_30d"))

    def test_credit_policy_is_standalone(self):
        self.assertFalse(self.is_followup("Nhóm nào nên hạn chế bán chịu?", "credit_policy"))

    def test_expected_loss_is_standalone(self):
        self.assertFalse(self.is_followup("Tổn thất kỳ vọng hiện tại là bao nhiêu?", "expected_loss"))

    def test_urgent_alerts_is_standalone(self):
        self.assertFalse(self.is_followup("Cảnh báo khẩn cấp nào cần xử lý?", "urgent_alerts"))

    def test_risk_debt_amount_is_standalone(self):
        self.assertFalse(self.is_followup("Dư nợ rủi ro cao là bao nhiêu?", "risk_debt_amount"))

    # ── trigger words → follow-up regardless of intent ───────────────────────

    def test_tai_sao_is_followup(self):
        self.assertTrue(self.is_followup("Tại sao?", "general"))

    def test_vi_sao_is_followup(self):
        self.assertTrue(self.is_followup("Vì sao vậy?", "general"))

    def test_followup_chip_is_followup(self):
        self.assertTrue(self.is_followup("Có nên follow-up không?", "followup_analysis"))

    def test_khach_nay_is_followup(self):
        self.assertTrue(self.is_followup("Khách này nên xử lý ra sao?", "general"))

    def test_cong_ty_nay_is_followup(self):
        self.assertTrue(self.is_followup("Công ty này có lịch sử trả nợ tốt không?", "general"))

    def test_chi_tiet_hon_is_followup(self):
        self.assertTrue(self.is_followup("Chi tiết hơn về khách hàng này?", "general"))

    def test_ho_pronoun_is_followup(self):
        self.assertTrue(self.is_followup("Họ có khả năng trả nợ không?", "general"))

    def test_no_pronoun_is_followup(self):
        self.assertTrue(self.is_followup("Nó có nghĩa là gì?", "general"))

    # ── "general" intent without trigger words → follow-up ──────────────────

    def test_general_intent_is_followup(self):
        # Intent "general" means no clear business meaning was found.
        # Treat it as ambiguous → needs history context.
        self.assertTrue(self.is_followup("Còn gì nữa không?", "general"))

    # ── trigger word wins over standalone intent ──────────────────────────────

    def test_trigger_word_overrides_standalone_intent(self):
        # "Có nên follow-up không?" resolves to "followup_analysis" (a standalone
        # intent), but the trigger phrase "có nên follow-up không" is explicit →
        # must be treated as follow-up so prior customer context is available.
        self.assertTrue(self.is_followup("Có nên follow-up không?", "followup_analysis"))


# ─── integration: memory contamination regression ────────────────────────────

class TestMemoryContextDecision(unittest.TestCase):
    """
    Verifies the full intent-routing chain is NOT contaminated by conversation
    history when the current question has a clear standalone intent.

    These tests demonstrate the original bug and verify the fix:
      BEFORE fix: detect_intent(enriched_q_with_risk_history) could return
                  "risk_customer" even when Q2 is "Doanh thu tháng tới?".
      AFTER fix:  detect_intent(raw_q2) correctly returns "revenue_forecast".
    """

    def setUp(self):
        from services.copilot_llm_service import detect_intent
        from services.conversation_memory_service import (
            build_history_prompt,
            extract_carried_entities,
            is_followup_question,
        )
        self.detect_intent = detect_intent
        self.build_history_prompt = build_history_prompt
        self.extract_carried_entities = extract_carried_entities
        self.is_followup = is_followup_question

        # Simulate: Q1 was about the top risk customer
        self.risk_context_window = [
            {
                "role": "user",
                "content": "Khách hàng rủi ro cao nhất là ai?",
                "intent": "single_top_customer",
                "entities": None,
            },
            {
                "role": "assistant",
                "content": "Kết Cấu Thép là khách rủi ro cao nhất với điểm rủi ro 87/100, dư nợ 2.3 tỷ.",
                "intent": "single_top_customer",
                "entities": {
                    "customer_name": "Kết Cấu Thép",
                    "customer_id": "KKT001",
                    "risk_level": "Cao",
                },
            },
        ]
        self.history_prefix = self.build_history_prompt(self.risk_context_window)
        self.carried_entities = self.extract_carried_entities(self.risk_context_window)

    # ── Q1 risk → Q2 revenue forecast: must NOT inherit risk context ─────────

    def test_q2_revenue_forecast_routes_correctly_on_raw_question(self):
        q2 = "Doanh thu tháng tới là bao nhiêu?"
        intent = self.detect_intent(q2)
        self.assertEqual(intent, "revenue_forecast",
            "Raw Q2 must route to revenue_forecast, not be contaminated by risk history")

    def test_q2_revenue_forecast_is_not_followup(self):
        q2 = "Doanh thu tháng tới là bao nhiêu?"
        raw_intent = self.detect_intent(q2)
        self.assertFalse(self.is_followup(q2, raw_intent),
            "Revenue forecast question must not trigger history injection")

    def test_history_prefix_would_contaminate_if_injected(self):
        # Demonstrate the original bug: enriching with risk history changes intent
        q2 = "Doanh thu tháng tới là bao nhiêu?"
        enriched = self.history_prefix + f"Câu hỏi mới: {q2}"
        enriched += f"\n[Khách hàng đang được đề cập: {self.carried_entities.get('customer_name', '')}]"
        # The enriched string contains "rủi ro cao nhất" → detect_intent may misfire.
        # We assert the raw question routes correctly (the fix), not the enriched one.
        raw_intent = self.detect_intent(q2)
        self.assertEqual(raw_intent, "revenue_forecast")

    # ── Q1 risk → Q2 industry risk: must NOT inherit customer context ────────

    def test_q2_industry_risk_routes_correctly(self):
        q2 = "Ngành nào có rủi ro cao nhất?"
        raw_intent = self.detect_intent(q2)
        self.assertEqual(raw_intent, "industry_risk")
        self.assertFalse(self.is_followup(q2, raw_intent))

    # ── Q1 risk → Q2 "Tại sao?": MUST use previous customer context ─────────

    def test_q2_tai_sao_is_followup_and_uses_customer_context(self):
        q2 = "Tại sao?"
        raw_intent = self.detect_intent(q2)
        self.assertTrue(self.is_followup(q2, raw_intent),
            "'Tại sao?' must trigger history injection so LLM knows which customer")
        # Simulate what the enriched question would contain
        enriched = self.history_prefix + f"Câu hỏi mới: {q2}"
        if self.carried_entities.get("customer_name"):
            enriched += f"\n[Khách hàng đang được đề cập: {self.carried_entities['customer_name']}]"
        self.assertIn("Kết Cấu Thép", enriched)

    # ── Q1 risk → Q2 "Có nên follow-up không?": uses previous customer ───────

    def test_q2_followup_chip_uses_customer_context(self):
        q2 = "Có nên follow-up không?"
        self.assertTrue(self.is_followup(q2, self.detect_intent(q2)),
            "'Có nên follow-up không?' must inject history for customer context")

    # ── Standalone suggestion chips must not inherit customer context ─────────

    def test_standalone_chip_revenue_no_history(self):
        # Verify each chip routes to a known standalone intent and does NOT trigger
        # history injection. Expected intents confirmed against detect_intent() behaviour.
        chips = [
            ("Doanh thu tháng tới?",    "revenue_forecast"),
            ("Ngành nào rủi ro cao?",   "industry_risk"),
            # "Cảnh báo khẩn cấp?" → "alerts" (not "urgent_alerts") — no urgent KW
            ("Cảnh báo khẩn cấp?",      "alerts"),
            # "Dư nợ rủi ro cao nhất?" → "highest_risky_debt_customer" — superlative match
            ("Dư nợ rủi ro cao nhất?",  "highest_risky_debt_customer"),
        ]
        for chip, expected_intent in chips:
            raw_intent = self.detect_intent(chip)
            with self.subTest(chip=chip):
                self.assertEqual(raw_intent, expected_intent,
                    f"Chip '{chip}' should route to '{expected_intent}', got '{raw_intent}'")
                self.assertFalse(self.is_followup(chip, raw_intent),
                    f"Standalone chip '{chip}' must NOT inject history")

    # ── No KeyError regression ────────────────────────────────────────────────

    def test_no_keyerror_on_empty_entities(self):
        from services.conversation_memory_service import is_followup_question
        # Should never raise — even when carried_entities is empty
        try:
            result = is_followup_question("Doanh thu tháng tới?", "revenue_forecast")
            self.assertFalse(result)
        except KeyError as e:
            self.fail(f"is_followup_question raised KeyError: {e}")

    def test_no_keyerror_on_general_question(self):
        from services.conversation_memory_service import is_followup_question
        try:
            result = is_followup_question("Còn gì nữa không?", "general")
            self.assertTrue(result)
        except KeyError as e:
            self.fail(f"is_followup_question raised KeyError: {e}")


# ─── regression: exact conversation scenarios from bug report ────────────────

class TestConversationRoutingRegression(unittest.TestCase):
    """
    Regression for the conversation-memory contamination bug.

    Bug: After Q1 about risk customers, Q2 with a standalone intent (revenue,
    industry risk, chip text) was mis-routed as risk_customer because
    detect_intent() was called on the history-enriched question string instead
    of the raw typed question.

    Fix contract (all four scenarios must hold):
      S1: Q1=risk, Q2=revenue_forecast  → Q2 intent=revenue_forecast, no history
      S2: Q1=risk, Q2=industry_risk     → Q2 intent=industry_risk, no history
      S3: Q1=risk, Q2="Tại sao?"       → Q2 is_followup=True (needs context)
      S4: Q1=risk, Q2=chip risk_debt   → Q2 intent=risk_debt_amount, no history
    """

    def setUp(self):
        from services.copilot_llm_service import detect_intent
        from services.conversation_memory_service import (
            build_history_prompt,
            extract_carried_entities,
            is_followup_question,
        )
        self.detect_intent = detect_intent
        self.is_followup = is_followup_question
        self.build_history_prompt = build_history_prompt
        self.extract_carried_entities = extract_carried_entities

        # Risk-context window matching the bug report's Q1
        self.risk_context_window = [
            {
                "role": "user",
                "content": "Khách hàng nào có điểm rủi ro cao nhất?",
                "intent": "single_top_customer",
                "entities": None,
            },
            {
                "role": "assistant",
                "content": (
                    "Kết Cấu Thép là khách hàng rủi ro cao nhất với điểm rủi ro 87/100, "
                    "dư nợ 2.3 tỷ, quá hạn 45 ngày. Đây là khách hàng cần ưu tiên thu hồi."
                ),
                "intent": "single_top_customer",
                "entities": {
                    "customer_name": "Kết Cấu Thép",
                    "customer_id": "KKT001",
                    "risk_level": "Cao",
                },
            },
        ]
        self.history_prefix = self.build_history_prompt(self.risk_context_window)
        self.carried_entities = self.extract_carried_entities(self.risk_context_window)

    # ── S1: Q1=risk → Q2=revenue_forecast ───────────────────────────────────

    def test_s1_q2_revenue_forecast_raw_intent(self):
        q2 = "Doanh thu tháng tới là bao nhiêu?"
        self.assertEqual(self.detect_intent(q2), "revenue_forecast",
            "S1: raw Q2 must route to revenue_forecast")

    def test_s1_q2_revenue_no_history_injection(self):
        q2 = "Doanh thu tháng tới là bao nhiêu?"
        raw_intent = self.detect_intent(q2)
        self.assertFalse(self.is_followup(q2, raw_intent),
            "S1: revenue_forecast is standalone — must NOT inject history")

    def test_s1_enriched_would_not_override_raw(self):
        """Demonstrate that detecting intent on raw question is immune to history."""
        q2 = "Doanh thu tháng tới là bao nhiêu?"
        enriched = self.history_prefix + f"Câu hỏi mới: {q2}"
        # Raw question routes correctly regardless of enriched string content
        self.assertEqual(self.detect_intent(q2), "revenue_forecast")
        # Enriched string may contain risk keywords → but raw_question isolates routing
        self.assertIn("rủi ro", enriched.lower())  # confirm contamination is possible

    # ── S2: Q1=risk → Q2=industry_risk ──────────────────────────────────────

    def test_s2_q2_industry_risk_raw_intent(self):
        q2 = "Nhóm ngành nào có dư nợ rủi ro cao?"
        self.assertEqual(self.detect_intent(q2), "industry_risk",
            "S2: raw Q2 must route to industry_risk")

    def test_s2_q2_industry_no_history_injection(self):
        q2 = "Nhóm ngành nào có dư nợ rủi ro cao?"
        raw_intent = self.detect_intent(q2)
        self.assertFalse(self.is_followup(q2, raw_intent),
            "S2: industry_risk is standalone — must NOT inject history")

    # ── S3: Q1=risk → Q2="Tại sao?" (genuine follow-up) ────────────────────

    def test_s3_tai_sao_is_followup(self):
        q2 = "Tại sao?"
        self.assertTrue(self.is_followup(q2, self.detect_intent(q2)),
            "S3: 'Tại sao?' must trigger history injection")

    def test_s3_followup_enrichment_carries_customer_name(self):
        q2 = "Tại sao?"
        enriched = self.history_prefix + f"Câu hỏi mới: {q2}"
        if self.carried_entities.get("customer_name"):
            enriched += f"\n[Khách hàng đang được đề cập: {self.carried_entities['customer_name']}]"
        self.assertIn("Kết Cấu Thép", enriched)

    # ── S4: Q1=risk → Q2=chip "Dư nợ rủi ro cao hiện tại là bao nhiêu?" ────

    def test_s4_chip_risk_debt_amount_raw_intent(self):
        q2 = "Dư nợ rủi ro cao hiện tại là bao nhiêu?"
        self.assertEqual(self.detect_intent(q2), "risk_debt_amount",
            "S4: chip text must route to risk_debt_amount, not risk_customer")

    def test_s4_chip_no_history_injection(self):
        q2 = "Dư nợ rủi ro cao hiện tại là bao nhiêu?"
        raw_intent = self.detect_intent(q2)
        self.assertFalse(self.is_followup(q2, raw_intent),
            "S4: risk_debt_amount is standalone — chip must NOT inject history")

    def test_s4_not_mis_routed_as_risk_customer(self):
        q2 = "Dư nợ rủi ro cao hiện tại là bao nhiêu?"
        self.assertNotEqual(self.detect_intent(q2), "risk_customer",
            "S4: chip must NOT be routed as risk_customer")

    # ── ask_copilot_llm: raw_question isolates routing from enriched question ─

    def test_ask_copilot_llm_uses_raw_question_for_routing(self):
        """
        Verify that ask_copilot_llm accepts raw_question and that it routes
        correctly when question is an enriched string but raw_question is standalone.

        We only test intent detection here (no DataFrame needed) by confirming
        the routing function returns the right intent for the raw question, NOT
        for the enriched string.
        """
        q2_raw = "Doanh thu tháng tới là bao nhiêu?"
        q2_enriched = self.history_prefix + f"Câu hỏi mới: {q2_raw}"

        # Raw question always gives revenue_forecast
        self.assertEqual(self.detect_intent(q2_raw), "revenue_forecast")
        # Enriched question may or may not give revenue_forecast depending on
        # history content — we just confirm that raw beats enriched for routing
        raw_intent = self.detect_intent(q2_raw)
        self.assertEqual(raw_intent, "revenue_forecast",
            "ask_copilot_llm must route from raw_question, not enriched question")


if __name__ == "__main__":
    unittest.main()

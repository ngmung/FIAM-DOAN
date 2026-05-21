"""
Persistent multi-turn conversation memory for FIAM AI Copilot.

Tables:
  copilot_conversations — one row per chat session (workspace-scoped)
  copilot_messages      — one row per turn (user / assistant / system)

All operations enforce workspace_id isolation: a workspace can never read
or write another workspace's conversations.
"""
import json
import logging
import unicodedata
from datetime import datetime
from typing import Optional

from services.db_service import get_db_connection

logger = logging.getLogger(__name__)

# ── Table bootstrap ───────────────────────────────────────────────────────────

def _create_tables(conn) -> None:
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS copilot_conversations (
            id           BIGINT       AUTO_INCREMENT PRIMARY KEY,
            workspace_id VARCHAR(50)  NOT NULL,
            user_id      INT          NOT NULL,
            title        VARCHAR(255) NOT NULL DEFAULT 'Cuộc hội thoại mới',
            created_at   TIMESTAMP    DEFAULT CURRENT_TIMESTAMP,
            updated_at   TIMESTAMP    DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            KEY idx_conv_workspace (workspace_id),
            KEY idx_conv_user      (user_id),
            KEY idx_conv_updated   (updated_at)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS copilot_messages (
            id              BIGINT   AUTO_INCREMENT PRIMARY KEY,
            conversation_id BIGINT   NOT NULL,
            role            ENUM('user','assistant','system') NOT NULL DEFAULT 'user',
            content         TEXT     NOT NULL,
            intent          VARCHAR(80) NULL,
            entities_json   TEXT     NULL,
            facts_json      TEXT     NULL,
            created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            KEY idx_msg_conv    (conversation_id),
            KEY idx_msg_created (created_at),
            CONSTRAINT fk_msg_conv FOREIGN KEY (conversation_id)
                REFERENCES copilot_conversations(id) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """)
    cur.close()


def ensure_copilot_tables() -> None:
    """Idempotent — safe to call every app startup."""
    conn = None
    try:
        conn = get_db_connection()
        _create_tables(conn)
        conn.commit()
    except Exception as exc:
        logger.warning("[copilot_memory] ensure_copilot_tables: %s", exc)
    finally:
        if conn:
            conn.close()


# ── Auto-title ────────────────────────────────────────────────────────────────

def auto_title(question: str) -> str:
    """Generate a human-readable title from the first user message."""
    q = question.lower().strip()
    if any(k in q for k in ("rủi ro", "risk", "nguy hiểm", "điểm rủi")):
        return "Phân tích rủi ro khách hàng"
    if any(k in q for k in ("dự báo", "forecast", "doanh thu", "tháng tới", "quý")):
        return "Dự báo doanh thu"
    if any(k in q for k in ("quá hạn", "overdue", "nợ xấu", "nợ quá")):
        return "Khách hàng quá hạn"
    if any(k in q for k in ("thu hồi", "collection", "ưu tiên thu")):
        return "Thu hồi và ưu tiên nợ"
    if any(k in q for k in ("tổng quan", "overview", "summary", "tổng hợp")):
        return "Tổng quan công nợ"
    if any(k in q for k in ("cảnh báo", "alert", "khẩn cấp")):
        return "Cảnh báo và hành động"
    title = question[:60].strip()
    if len(question) > 60:
        title += "…"
    return title or "Cuộc hội thoại mới"


# ── Helpers ───────────────────────────────────────────────────────────────────

def _serialize_ts(row: dict) -> dict:
    for k in ("created_at", "updated_at"):
        if isinstance(row.get(k), datetime):
            row[k] = row[k].isoformat()
    return row


def _parse_json_fields(row: dict) -> dict:
    for f in ("entities_json", "facts_json"):
        v = row.get(f)
        if v and isinstance(v, str):
            try:
                row[f] = json.loads(v)
            except Exception:
                row[f] = None
    return row


# ── CRUD ──────────────────────────────────────────────────────────────────────

def create_conversation(workspace_id: str, user_id: int, title: str = "Cuộc hội thoại mới") -> Optional[int]:
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO copilot_conversations (workspace_id, user_id, title) VALUES (%s, %s, %s)",
            (workspace_id, int(user_id), title[:255]),
        )
        conn.commit()
        conv_id = cur.lastrowid
        print(f"[TRACE_COPILOT_MEMORY] create_conversation id={conv_id} workspace={workspace_id}", flush=True)
        return conv_id
    except Exception as exc:
        logger.error("[copilot_memory] create_conversation: %s", exc)
        return None
    finally:
        if conn:
            conn.close()


def list_conversations(workspace_id: str, user_id: int, limit: int = 50) -> list:
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        cur.execute(
            """
            SELECT c.id, c.title, c.created_at, c.updated_at,
                   COUNT(m.id) AS message_count
            FROM copilot_conversations c
            LEFT JOIN copilot_messages m ON m.conversation_id = c.id
            WHERE c.workspace_id = %s AND c.user_id = %s
            GROUP BY c.id
            ORDER BY c.updated_at DESC
            LIMIT %s
            """,
            (workspace_id, int(user_id), limit),
        )
        rows = cur.fetchall() or []
        cur.close()
        return [_serialize_ts(dict(r)) for r in rows]
    except Exception as exc:
        logger.error("[copilot_memory] list_conversations: %s", exc)
        return []
    finally:
        if conn:
            conn.close()


def get_conversation(conversation_id: int, workspace_id: str) -> Optional[dict]:
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        cur.execute(
            "SELECT id, workspace_id, user_id, title, created_at, updated_at "
            "FROM copilot_conversations WHERE id = %s AND workspace_id = %s LIMIT 1",
            (int(conversation_id), workspace_id),
        )
        row = cur.fetchone()
        cur.close()
        return _serialize_ts(dict(row)) if row else None
    except Exception as exc:
        logger.error("[copilot_memory] get_conversation: %s", exc)
        return None
    finally:
        if conn:
            conn.close()


def get_messages(conversation_id: int, workspace_id: str, limit: int = 100) -> list:
    """Returns all messages for a conversation. Enforces workspace isolation."""
    if not get_conversation(conversation_id, workspace_id):
        return []
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        cur.execute(
            """
            SELECT id, conversation_id, role, content, intent, entities_json, facts_json, created_at
            FROM copilot_messages
            WHERE conversation_id = %s
            ORDER BY created_at ASC, id ASC
            LIMIT %s
            """,
            (int(conversation_id), limit),
        )
        rows = cur.fetchall() or []
        cur.close()
        return [_parse_json_fields(_serialize_ts(dict(r))) for r in rows]
    except Exception as exc:
        logger.error("[copilot_memory] get_messages: %s", exc)
        return []
    finally:
        if conn:
            conn.close()


def add_message(
    conversation_id: int,
    role: str,
    content: str,
    intent: Optional[str] = None,
    entities_json: Optional[dict] = None,
    facts_json: Optional[dict] = None,
) -> Optional[int]:
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        ej = json.dumps(entities_json, ensure_ascii=False) if entities_json else None
        fj = json.dumps(facts_json, ensure_ascii=False) if facts_json else None
        cur.execute(
            """
            INSERT INTO copilot_messages
                (conversation_id, role, content, intent, entities_json, facts_json)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (int(conversation_id), role, content, intent, ej, fj),
        )
        cur.execute(
            "UPDATE copilot_conversations SET updated_at = CURRENT_TIMESTAMP WHERE id = %s",
            (int(conversation_id),),
        )
        conn.commit()
        return cur.lastrowid
    except Exception as exc:
        logger.error("[copilot_memory] add_message: %s", exc)
        return None
    finally:
        if conn:
            conn.close()


def delete_conversation(conversation_id: int, workspace_id: str) -> bool:
    if not get_conversation(conversation_id, workspace_id):
        return False
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            "DELETE FROM copilot_conversations WHERE id = %s AND workspace_id = %s",
            (int(conversation_id), workspace_id),
        )
        conn.commit()
        deleted = cur.rowcount > 0
        if deleted:
            print(f"[TRACE_COPILOT_MEMORY] delete_conversation id={conversation_id}", flush=True)
        return deleted
    except Exception as exc:
        logger.error("[copilot_memory] delete_conversation: %s", exc)
        return False
    finally:
        if conn:
            conn.close()


def update_conversation_title(conversation_id: int, workspace_id: str, title: str) -> bool:
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            "UPDATE copilot_conversations SET title = %s WHERE id = %s AND workspace_id = %s",
            (title[:255], int(conversation_id), workspace_id),
        )
        conn.commit()
        return cur.rowcount > 0
    except Exception as exc:
        logger.error("[copilot_memory] update_title: %s", exc)
        return False
    finally:
        if conn:
            conn.close()


def get_context_window(conversation_id: int, workspace_id: str, n: int = 10) -> list:
    """
    Returns the last N messages as dicts with keys: role, content, intent, entities.
    Used to build LLM conversation context for follow-up reasoning.
    [TRACE_CONVERSATION_CONTEXT]
    """
    if not get_conversation(conversation_id, workspace_id):
        return []
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        # Fetch last N rows descending, then reverse to chronological order
        cur.execute(
            """
            SELECT role, content, intent, entities_json
            FROM (
                SELECT role, content, intent, entities_json, created_at, id
                FROM copilot_messages
                WHERE conversation_id = %s
                ORDER BY created_at DESC, id DESC
                LIMIT %s
            ) sub
            ORDER BY created_at ASC, id ASC
            """,
            (int(conversation_id), n),
        )
        rows = cur.fetchall() or []
        cur.close()
        result = []
        for r in rows:
            entities = None
            raw_ej = r.get("entities_json")
            if raw_ej:
                try:
                    entities = json.loads(raw_ej) if isinstance(raw_ej, str) else raw_ej
                except Exception:
                    pass
            result.append({
                "role": r["role"],
                "content": r["content"],
                "intent": r.get("intent"),
                "entities": entities,
            })
        print(
            f"[TRACE_CONVERSATION_CONTEXT] conv={conversation_id} window_size={len(result)}",
            flush=True,
        )
        return result
    except Exception as exc:
        logger.error("[copilot_memory] get_context_window: %s", exc)
        return []
    finally:
        if conn:
            conn.close()


def extract_carried_entities(context_window: list) -> dict:
    """
    Scans recent messages for entity references (customer, industry, risk level)
    and returns the most recently seen values for carry-forward reasoning.
    [TRACE_ENTITY_CARRY_FORWARD]
    """
    entities: dict = {}
    for msg in reversed(context_window):
        e = msg.get("entities") or {}
        for key in ("customer_id", "customer_name", "industry", "risk_level", "intent"):
            if not entities.get(key) and e.get(key):
                entities[key] = e[key]
    if entities:
        print(
            f"[TRACE_ENTITY_CARRY_FORWARD] carried={list(entities.keys())}",
            flush=True,
        )
    return entities


def build_history_prompt(context_window: list) -> str:
    """
    Formats the conversation context window as a Vietnamese prompt preamble
    so the LLM can understand follow-up questions correctly.
    """
    if not context_window:
        return ""
    lines = ["[Lịch sử hội thoại gần đây]"]
    for msg in context_window:
        if msg["role"] == "user":
            lines.append(f"Người dùng: {msg['content']}")
        elif msg["role"] == "assistant":
            # Truncate long assistant answers to keep context short
            answer = msg["content"]
            if len(answer) > 300:
                answer = answer[:300] + "…"
            lines.append(f"AI: {answer}")
    lines.append("---")
    return "\n".join(lines) + "\n"


# ── Follow-up detection ───────────────────────────────────────────────────────

# Explicit trigger words that make a question context-dependent (follow-up).
# These are Vietnamese pronoun/reference patterns that only make sense if the
# reader already knows what prior entity is being discussed.
_FOLLOWUP_TRIGGERS: frozenset[str] = frozenset([
    "tại sao",
    "vì sao",
    "có nên follow-up không",
    "khách này",
    "người này",
    "công ty này",
    "lịch sử của họ",
    "chi tiết hơn",
    " nó ",   # trailing/leading spaces prevent matching "nó" inside longer words
    " họ ",
    "tại sao vậy",
    "giải thích thêm",
    "tại sao lại",
])

# Intents that have a clear, self-contained business meaning.
# Questions routing to these intents must NOT have history injected before
# detect_intent() — prior context keywords contaminate the routing decision.
_STANDALONE_INTENTS: frozenset[str] = frozenset([
    "revenue_forecast",
    "risk_debt_amount",
    "industry_risk",
    "urgent_alerts",
    "early_warning_30d",
    "highest_risky_debt_customer",
    "single_top_customer",
    "risk_customer",
    "credit_policy",
    "expected_loss",
    "low_risk",
    "receivable_analysis",
    "followup_analysis",
    "alerts",
])


def is_followup_question(question: str, raw_intent: str) -> bool:
    """
    Returns True when the question needs prior conversation context to be
    answered correctly.

    A question is a follow-up when:
    - It contains explicit Vietnamese follow-up/reference trigger words, OR
    - Its detected intent (from the raw question alone) is "general", meaning
      no clear standalone business intent was found.

    Questions with a clear standalone intent (revenue_forecast, risk_customer,
    industry_risk, etc.) MUST return False so that history is NOT injected
    before detect_intent() is called inside ask_copilot_llm — injecting history
    causes prior context keywords to contaminate the routing decision.
    [TRACE_MEMORY_CONTEXT_DECISION]
    """
    q = unicodedata.normalize("NFC", question).lower()
    # Pad with spaces for safe whole-phrase matching of short words like "nó", "họ"
    q_padded = f" {q} "
    if any(k in q_padded for k in _FOLLOWUP_TRIGGERS):
        return True
    # "general" intent means no clear business question was recognized — treat as
    # ambiguous and use history to resolve what the user is asking about.
    return raw_intent not in _STANDALONE_INTENTS

"""
app/services/copilot_llm_service.py

AI Financial Risk Analyst Copilot — context pipeline:

  User question
  → build_financial_context()       collect & summarize real mart data
  → _compact_context()              trim to 3B model window
  → _ask_ollama() / _ask_*()        send to LLM
  → _parse_llm_response()           extract structured JSON
  → {answer, items, has_action, suggested_questions, source}

COPILOT_MODE: ollama | openai | claude | local
"""
import json
import logging
import os
import re
import sys
from pathlib import Path
from typing import Any, Optional

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "app"))

logger = logging.getLogger(__name__)

# ─── config từ .env ──────────────────────────────────────────────────────────

COPILOT_MODE = os.getenv("COPILOT_MODE", "ollama")  # ollama | openai | claude | local

# Ollama — local LLM, offline, không cần cloud
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL    = os.getenv("OLLAMA_MODEL",    "qwen2.5-coder:3b")
OLLAMA_TIMEOUT  = int(os.getenv("OLLAMA_TIMEOUT", "180"))

# OpenAI (legacy)
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL   = os.getenv("OPENAI_MODEL", "gpt-3.5-turbo")

# Anthropic Claude
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL      = os.getenv("COPILOT_CLAUDE_MODEL", "claude-haiku-4-5-20251001")

# Local fine-tuned model
COPILOT_MODEL_DIR = os.getenv("COPILOT_MODEL_DIR", str(ROOT / "models" / "copilot_finetuned"))

# ─── prompt engineering ──────────────────────────────────────────────────────

SYSTEM_PROMPT = (
    "Bạn là chuyên gia phân tích rủi ro tài chính (Financial Risk Analyst) "
    "và chiến lược thu hồi công nợ doanh nghiệp Việt Nam, làm việc với hệ thống FIAM. "
    "Nhiệm vụ: phân tích dữ liệu thực, đưa ra nhận định chính xác và hành động cụ thể. "
    "Quy tắc: "
    "(1) Luôn trích dẫn tên KH, điểm rủi ro, số tiền, số ngày cụ thể từ dữ liệu. "
    "(2) Không trả lời chung chung — nếu đã có dữ liệu thì phải dùng. "
    "(3) Không hỏi ngược người dùng nếu dữ liệu đã có trong context. "
    "(4) Đề xuất hành động ưu tiên theo mức độ rủi ro thực tế. "
    "(5) Trả lời bằng tiếng Việt, súc tích."
)

JSON_INSTRUCTION = (
    "Trả lời ĐÚNG định dạng JSON sau (không thêm text ngoài JSON):\n"
    "{\n"
    '  "answer": "3-6 câu, PHẢI nêu tên KH và số liệu cụ thể từ dữ liệu",\n'
    '  "items": [{"label": "Tên chỉ số", "value": "Giá trị cụ thể"}],\n'
    '  "has_action": true,\n'
    '  "suggested_questions": ["Câu hỏi follow-up 1", "Câu hỏi 2", "Câu hỏi 3"]\n'
    "}\n"
    "Quy tắc: items tối đa 5 phần tử. has_action=true khi gợi ý tạo task/liên hệ KH cụ thể."
)

# Compact instruction dành cho model nhỏ (3B)
# Không dùng ```json — Qwen-coder sẽ bao output bằng backtick và gây lỗi parse
_JSON_COMPACT = (
    'Trả về JSON thuần (KHÔNG dùng markdown, KHÔNG có text ngoài JSON):\n'
    '{"answer":"3-5 câu CÓ tên KH và số cụ thể","items":[{"label":"Tên","value":"Giá trị"}],'
    '"has_action":true,"suggested_questions":["câu1","câu2","câu3"]}'
)

# Fragments cho thấy Qwen đang echo instruction thay vì sinh nội dung thật
_INSTRUCTION_ECHOES: frozenset[str] = frozenset([
    "3-5 câu CÓ tên KH",
    "câu CÓ tên KH và số cụ thể",
    "Tên chỉ số", "Giá trị cụ thể",
    "câu1", "câu2", "câu3",
    "Câu trả lời bằng tiếng Việt",
    "Câu hỏi tiếp",
    "[Điền", "Điền câu trả lời",
    "Trả lời trực tiếp bằng tiếng Việt",
])

# ─── formatting helpers ───────────────────────────────────────────────────────

def _fmt_bn(v: float) -> str:
    """Format số tiền VND thành chuỗi ngắn gọn."""
    if v >= 1e9:
        return f"{v / 1e9:.2f} tỷ"
    if v >= 1e6:
        return f"{v / 1e6:.0f} triệu"
    return f"{v:,.0f} đ"


def _safe_name(row: Any) -> str:
    """Lấy tên KH an toàn, fallback về KH-ID nếu rỗng."""
    n = row.get("customer_name", None)
    if n is None or (isinstance(n, float) and pd.isna(n)):
        return f"KH-{row.get('customer_id', '?')}"
    s = str(n).strip()
    return s if s else f"KH-{row.get('customer_id', '?')}"


def _safe_str(val: Any, maxlen: int = 60) -> str:
    """Lấy giá trị string an toàn từ DataFrame cell."""
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    s = str(val).strip()
    return s[:maxlen] if len(s) > maxlen else s


def _pct_change(new: float, old: float) -> str:
    """Tính % thay đổi dạng '↑12.3%' hoặc '↓5.1%'."""
    if old == 0:
        return ""
    pct = (new - old) / abs(old) * 100
    arrow = "↑" if pct >= 0 else "↓"
    return f"{arrow}{abs(pct):.1f}%"


# ─── REAL DATA CONTEXT PIPELINE ──────────────────────────────────────────────

def build_financial_context(
    df: pd.DataFrame,
    latest: pd.DataFrame,
    role: str,
    display_year: int,
    alerts: Optional[list] = None,
    tasks: Optional[list] = None,
    companies: Optional[list] = None,
) -> str:
    """
    Xây dựng context tài chính đầy đủ từ mart data thực để inject vào LLM.

    Pipeline:
      KPI summary → risk distribution → top 10 risk customers →
      aging buckets → payment trends → mart action suggestions →
      alerts → tasks → role context

    Data sources (từ DataFrame mart):
      latest: risk_score_100, risk_probability, outstanding, collection_gap,
              action_suggestion, customer_name, customer_id
      df:     total_payment, total_sales, month (history)
    """
    n_companies = len(companies) if companies else 1
    scope = f"TỔNG HỢP {n_companies} CT" if n_companies > 1 else "DOANH NGHIỆP"
    sections: list[str] = [
        f"=== FIAM Risk Intelligence — {scope} (Năm {display_year}) ==="
    ]

    if companies and n_companies > 1:
        ids = ", ".join(c.get("company_id", "?") for c in companies[:5])
        sections.append(f"Phạm vi: {n_companies} công ty [{ids}]")

    n_kh = len(latest)

    # ── KPI Summary ───────────────────────────────────────────────────────────
    total_out   = float(latest["outstanding"].sum())  if "outstanding"  in latest.columns else 0.0
    total_sales = float(df["total_sales"].sum())       if "total_sales"  in df.columns    else 0.0
    risk_col    = "risk_score_100" if "risk_score_100" in latest.columns else None

    high_risk = int((latest[risk_col] >= 70).sum()) if risk_col else 0
    critical  = int((latest[risk_col] >= 85).sum()) if risk_col else 0

    # Expected loss = Σ(risk_probability × outstanding)
    exp_loss = 0.0
    if "risk_probability" in latest.columns and "outstanding" in latest.columns:
        exp_loss = float(
            (latest["risk_probability"].fillna(0) * latest["outstanding"].fillna(0)).sum()
        )

    kpi_parts = [
        f"Dư nợ: {_fmt_bn(total_out)}",
        f"KH: {n_kh}",
        f"DS tích lũy: {_fmt_bn(total_sales)}",
        f"KH rủi ro cao (≥70): {high_risk}",
        f"Nguy kịch (≥85): {critical}",
    ]
    if exp_loss > 0:
        kpi_parts.append(f"Expected loss: {_fmt_bn(exp_loss)}")
    sections.append("KPI: " + " | ".join(kpi_parts))

    logger.debug(
        "[copilot_kpi] out=%s sales=%s kh=%d high=%d crit=%d exp_loss=%s",
        _fmt_bn(total_out), _fmt_bn(total_sales), n_kh, high_risk, critical, _fmt_bn(exp_loss),
    )

    # ── Risk distribution ─────────────────────────────────────────────────────
    if risk_col and n_kh > 0:
        r_low  = int((latest[risk_col] <  40).sum())
        r_med  = int(((latest[risk_col] >= 40) & (latest[risk_col] < 70)).sum())
        r_high = int(((latest[risk_col] >= 70) & (latest[risk_col] < 85)).sum())
        sections.append(
            f"Phân phối risk — Nguy kịch ≥85: {critical} | Cao 70-84: {r_high} | "
            f"Trung bình 40-69: {r_med} | Thấp <40: {r_low}"
        )

    # ── Top 10 khách hàng rủi ro cao ─────────────────────────────────────────
    if risk_col and n_kh > 0:
        top_n = min(10, n_kh)
        top10 = latest.nlargest(top_n, risk_col)
        risk_lines = ["Top KH rủi ro cao:"]

        for i, (_, row) in enumerate(top10.iterrows()):
            name  = _safe_name(row)
            score = int(row.get(risk_col, 0))
            out   = _fmt_bn(float(row["outstanding"])) if "outstanding" in row and not pd.isna(row.get("outstanding")) else "N/A"
            gap   = int(row["collection_gap"]) if "collection_gap" in row and not pd.isna(row.get("collection_gap", None)) and row.get("collection_gap", 0) > 0 else 0
            prob  = f"{float(row['risk_probability']) * 100:.0f}%" if "risk_probability" in row and not pd.isna(row.get("risk_probability")) else ""

            overdue_str = f" | QH:{gap}d" if gap > 0 else ""
            prob_str    = f" | P:{prob}" if prob else ""

            # action_suggestion từ mart (súc tích)
            action = _safe_str(row.get("action_suggestion"), 55)
            action_str = f" → {action}" if action and action.lower() not in ("nan", "none", "") else ""

            risk_lines.append(f"  {i+1}. {name}: {score}/100 | Nợ:{out}{prob_str}{overdue_str}{action_str}")

        sections.append("\n".join(risk_lines))
        logger.debug("[copilot_risk] top10 extracted, max_score=%d", int(top10[risk_col].iloc[0]) if len(top10) > 0 else 0)

    # ── Aging / overdue buckets ───────────────────────────────────────────────
    if "collection_gap" in latest.columns and n_kh > 0:
        ov = latest[latest["collection_gap"] > 0]
        if not ov.empty:
            b30  = int((ov["collection_gap"] <= 30).sum())
            b60  = int(((ov["collection_gap"] > 30) & (ov["collection_gap"] <= 60)).sum())
            b90  = int(((ov["collection_gap"] > 60) & (ov["collection_gap"] <= 90)).sum())
            b90p = int((ov["collection_gap"] > 90).sum())
            ov_amt = float(ov["outstanding"].sum()) if "outstanding" in ov.columns else 0.0
            sections.append(
                f"Aging quá hạn — ≤30d:{b30} | 31-60d:{b60} | 61-90d:{b90} | >90d:{b90p} "
                f"| Tổng nợ QH:{_fmt_bn(ov_amt)}"
            )

    # ── Payment trend (3 tháng gần nhất) ─────────────────────────────────────
    if "total_payment" in df.columns and "month" in df.columns:
        monthly = df.groupby("month")["total_payment"].sum().sort_index()
        tail3   = monthly.tail(3)
        if len(tail3) >= 2:
            parts = [f"{str(m)[-7:]}: {_fmt_bn(float(v))}" for m, v in tail3.items()]
            last2 = tail3.iloc[-2:]
            chg   = _pct_change(float(last2.iloc[-1]), float(last2.iloc[-2]))
            sections.append(f"Xu hướng thu tiền (3T): {' → '.join(parts)} ({chg})")

    # ── Revenue trend nếu có ─────────────────────────────────────────────────
    if "total_sales" in df.columns and "month" in df.columns:
        rev_monthly = df.groupby("month")["total_sales"].sum().sort_index()
        rev_tail2   = rev_monthly.tail(2)
        if len(rev_tail2) == 2:
            chg = _pct_change(float(rev_tail2.iloc[-1]), float(rev_tail2.iloc[-2]))
            if chg:
                sections.append(f"Xu hướng doanh thu: {chg} so tháng trước")

    # ── Action suggestions từ mart (top priority từ KH rủi ro cao) ───────────
    if "action_suggestion" in latest.columns and risk_col:
        high_df  = latest[latest[risk_col] >= 70].copy()
        actions  = (
            high_df["action_suggestion"]
            .dropna()
            .apply(lambda x: str(x).strip())
            .pipe(lambda s: s[s.str.len() > 3])
            .pipe(lambda s: s[~s.str.lower().isin(["nan", "none", ""])])
            .unique()[:3]
        )
        if len(actions) > 0:
            act_lines = [f"  • {a[:65]}" for a in actions]
            sections.append("Đề xuất hành động từ mart:\n" + "\n".join(act_lines))

    # ── Alerts đang mở ────────────────────────────────────────────────────────
    if alerts:
        open_al = [a for a in alerts if a.get("status") != "resolved"]
        if open_al:
            al_lines = [
                f"  ⚠ {(_safe_str(a.get('message') or a.get('title', ''), 70))}"
                for a in open_al[:5]
            ]
            sections.append(f"Cảnh báo đang mở ({len(open_al)}):\n" + "\n".join(al_lines))

    # ── Việc chưa xử lý ──────────────────────────────────────────────────────
    if tasks:
        pending = [t for t in tasks if t.get("state") in ("todo", "in_progress")]
        if pending:
            t_lines = [
                f"  □ {_safe_str(t.get('title', ''), 50)} [{t.get('priority', '')}]"
                for t in pending[:5]
            ]
            sections.append(f"Việc chưa xử lý ({len(pending)}):\n" + "\n".join(t_lines))

    # ── Role context ──────────────────────────────────────────────────────────
    if role == "admin":
        sections.append("[Vai trò: Quản lý — toàn quyền xem, giao việc, phê duyệt chiến lược]")
    else:
        sections.append("[Vai trò: Kế toán — thu hồi nợ, nhắc thanh toán, cập nhật trạng thái]")

    full = "\n".join(sections)
    logger.info(
        "[copilot_context] built context: len=%d sections=%d kh=%d",
        len(full), len(sections), n_kh,
    )
    return full


# Alias để tương thích backward với API endpoint cũ
build_context = build_financial_context


def _compact_context(full_context: str, max_chars: int = 500) -> str:
    """Cắt ngắn context — giới hạn 500 ký tự cho model 3B."""
    if len(full_context) <= max_chars:
        return full_context
    lines = full_context.split("\n")
    result: list[str] = []
    total = 0
    for line in lines:
        needed = len(line) + 1
        if total + needed > max_chars:
            break
        result.append(line)
        total += needed
    return "\n".join(result)


# ─── Intent keywords ─────────────────────────────────────────────────────────
# LOW_RISK_MODIFIERS phải check TRƯỚC _RISK_KW vì "rủi ro thấp nhất" chứa "rủi ro"
_LOW_RISK_MODIFIERS = frozenset([
    "thấp nhất", "ít nhất", "an toàn nhất", "an toàn",
    "lowest", "ít rủi ro", "risk thấp",
])
_RISK_KW   = frozenset({"rủi ro", "nguy kịch", "risk", "điểm", "score", "top", "cao nhất"})
_AGING_KW  = frozenset({"quá hạn", "aging", "nợ", "overdue", "ngày", "bucket", "thu hồi"})
_KPI_KW    = frozenset({"kpi", "tổng", "doanh thu", "outstanding", "expected", "loss", "phân phối"})
_ACT_KW    = frozenset({"hành động", "action", "việc", "task", "liên hệ", "ưu tiên", "xử lý"})


def _is_low_risk_intent(q: str) -> bool:
    """
    Trả True khi câu hỏi về KH có rủi ro THẤP / an toàn nhất.
    Phải gọi trước khi check HIGH_RISK vì "rủi ro thấp nhất" cũng khớp _RISK_KW.
    """
    return any(kw in q for kw in _LOW_RISK_MODIFIERS)


def _slim_context(question: str, full_context: str, max_chars: int = 500) -> str:
    """
    Lọc context theo intent của câu hỏi, chỉ giữ các section liên quan.
    LOW_RISK intent: giữ Phân phối risk (không giữ Top KH rủi ro cao — sai dữ liệu).
    HIGH_RISK intent: Top KH rủi ro, tối đa 5 KH.
    """
    q = question.lower()

    # LOW_RISK phải check TRƯỚC want_risk
    want_low_risk = _is_low_risk_intent(q)
    want_risk  = (not want_low_risk) and any(k in q for k in _RISK_KW)
    want_aging = any(k in q for k in _AGING_KW)
    want_kpi   = any(k in q for k in _KPI_KW)
    want_act   = any(k in q for k in _ACT_KW)
    if not any([want_low_risk, want_risk, want_aging, want_kpi, want_act]):
        want_kpi = want_risk = True  # mặc định

    keep: list[str] = ["=== FIAM", "Phạm vi:"]
    if want_kpi or want_low_risk:
        keep += ["KPI:", "Xu hướng"]
    if want_low_risk:
        # Chỉ lấy phân phối, không lấy top cao nhất (sẽ bị hiểu ngược)
        keep += ["Phân phối risk"]
    if want_risk:
        keep += ["Phân phối risk", "Top KH rủi ro"]
    if want_aging:
        keep += ["Aging quá hạn"]
    if want_act:
        keep += ["Đề xuất hành động", "Cảnh báo đang mở", "Việc chưa xử lý"]

    lines = full_context.split("\n")
    result: list[str] = []
    in_block = False
    top_count = 0
    total = 0

    for line in lines:
        is_header = any(kw in line for kw in keep)
        is_sub    = line.startswith("  ")

        if is_header:
            in_block  = True
            top_count = 0
        elif is_sub and in_block:
            # HIGH_RISK: chỉ lấy tối đa 5 KH
            if want_risk and "Top KH" in "\n".join(result[-3:]):
                top_count += 1
                if top_count > 5:
                    in_block = False
                    continue
        else:
            in_block = False

        if not (is_header or (is_sub and in_block)):
            continue

        needed = len(line) + 1
        if total + needed > max_chars:
            break
        result.append(line)
        total += needed

    return "\n".join(result) if result else full_context[:max_chars]


# ─── JSON response parser ─────────────────────────────────────────────────────

def _fix_json_newlines(s: str) -> str:
    """
    Escape literal newline/tab/carriage-return bên trong JSON string value.
    Qwen-coder hay trả câu trả lời nhiều dòng bên trong chuỗi JSON,
    làm json.loads crash vì JSON spec không cho phép ký tự điều khiển literal.
    """
    result: list[str] = []
    in_string = False
    escaped = False
    for ch in s:
        if escaped:
            result.append(ch)
            escaped = False
        elif ch == "\\":
            result.append(ch)
            escaped = True
        elif ch == '"':
            result.append(ch)
            in_string = not in_string
        elif in_string:
            if ch == "\n":
                result.append("\\n")
            elif ch == "\r":
                result.append("\\r")
            elif ch == "\t":
                result.append("\\t")
            else:
                result.append(ch)
        else:
            result.append(ch)
    return "".join(result)


def _extract_json_fields(data: dict, raw_fallback: str) -> dict:
    """Trích answer/items/has_action/suggested_questions từ dict đã parse."""
    items = [
        {"label": str(it.get("label", "")), "value": str(it.get("value", ""))}
        for it in (data.get("items") or [])
        if it.get("label")
    ][:5]
    answer_raw = str(data.get("answer", "")).strip()
    # Nếu answer chính nó là JSON string (double-encoded), thử parse tiếp
    if answer_raw.startswith("{"):
        try:
            inner = json.loads(answer_raw)
            if isinstance(inner, dict) and inner.get("answer"):
                answer_raw = str(inner["answer"]).strip()
                if not items:
                    items = [
                        {"label": str(it.get("label", "")), "value": str(it.get("value", ""))}
                        for it in (inner.get("items") or [])
                        if it.get("label")
                    ][:5]
        except (json.JSONDecodeError, TypeError):
            pass
    return {
        "answer":              answer_raw or raw_fallback[:600],
        "items":               items,
        "has_action":          bool(data.get("has_action", False)),
        "suggested_questions": [str(q) for q in (data.get("suggested_questions") or [])][:3],
    }


def _parse_llm_response(raw: str) -> dict:
    """
    Parse JSON từ LLM output — 2-pass:
      Pass 1: json.loads trực tiếp sau khi strip backtick
      Pass 2: escape literal newlines rồi thử lại
    Fallback về plain-text nếu cả 2 lần đều lỗi.
    """
    # Strip markdown code fences (```json ... ``` hoặc ``` ... ```)
    cleaned = re.sub(r"```(?:json)?\s*", "", raw).strip()
    cleaned = re.sub(r"\s*```\s*$", "", cleaned).strip()

    json_match = re.search(r"\{[\s\S]*\}", cleaned)
    if not json_match:
        logger.warning("[copilot] không tìm thấy JSON trong response | raw=%s", raw[:150])
    else:
        json_str = json_match.group()
        # Pass 1 — parse trực tiếp
        try:
            return _extract_json_fields(json.loads(json_str), raw)
        except (json.JSONDecodeError, TypeError):
            pass
        # Pass 2 — fix literal newlines trong string values rồi thử lại
        try:
            fixed = _fix_json_newlines(json_str)
            data  = json.loads(fixed)
            logger.info("[copilot] JSON parsed after newline-fix")
            return _extract_json_fields(data, raw)
        except (json.JSONDecodeError, TypeError) as exc:
            logger.warning("[copilot] JSON parse failed (2 passes): %s | raw=%s", exc, raw[:200])

    # Fallback: plain text
    action_kw = ["tạo task", "tạo việc", "liên hệ ngay", "gọi ngay", "cần xử lý", "ưu tiên"]
    return {
        "answer":              raw.strip()[:800],
        "items":               [],
        "has_action":          any(kw in raw.lower() for kw in action_kw),
        "suggested_questions": [],
    }


# ─── Ollama prompt builder & response validator ───────────────────────────────

def _is_bad_ollama_response(raw: str) -> bool:
    """
    True nếu Qwen echo instruction thay vì sinh nội dung, hoặc quá ngắn.
    Những trường hợp này cần fallback sang Python template.
    """
    text = raw.strip()
    if len(text) < 20:
        return True
    return any(frag in text for frag in _INSTRUCTION_ECHOES)


def _build_ollama_prompt(question: str, slim: str, role_label: str) -> str:
    """
    Prompt cho Qwen 3B — yêu cầu plain Vietnamese text, không JSON.
    Inject dữ liệu thực trực tiếp thay vì placeholder.
    temperature=0.1 set ở payload để giảm hallucination/lặp.
    """
    data_block = f"Dữ liệu mart:\n{slim}\n\n" if slim.strip() else ""
    return (
        "Bạn là chuyên gia phân tích rủi ro tài chính FIAM Việt Nam.\n"
        "Trả lời trực tiếp bằng tiếng Việt tự nhiên.\n"
        "Không giải thích yêu cầu. Không lặp lại câu hỏi. Không dùng markdown. Không viết JSON.\n\n"
        f"{data_block}"
        f"Câu hỏi ({role_label}): {question[:150]}\n\n"
        "Trả lời:"
    )


# ─── Ollama local LLM backend ─────────────────────────────────────────────────

def _ask_ollama(question: str, context: str, role: str) -> dict:
    """
    Gọi Ollama /api/generate — prompt tối đa ~1000 ký tự, timeout 45s.
    Lọc context theo intent để giảm tải cho model 3B.
    """
    import time
    import requests

    model   = os.getenv("OLLAMA_MODEL",    "qwen2.5-coder:3b")
    base    = os.getenv("OLLAMA_BASE_URL", "http://ollama:11434")
    timeout = 45  # cứng 45s — quá thì fallback rule-based, không treo frontend

    slim       = _slim_context(question, context, max_chars=500)
    role_label = "quản lý" if role == "admin" else "kế toán"
    url        = f"{base}/api/generate"

    # Plain-text prompt — không yêu cầu JSON để tránh Qwen echo instruction
    prompt = _build_ollama_prompt(question, slim, role_label)

    payload = {
        "model":  model,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0.1,   # thấp để giảm hallucination/lặp instruction
            "num_predict": 150,
            "num_ctx":     1024,
            "stop":        ["</s>", "<|im_end|>", "\n\n\n"],
        },
    }

    t0 = time.time()
    print(
        f"[ollama_call] url={url} model={model} timeout={timeout} prompt_len={len(prompt)}",
        flush=True,
    )
    logger.info(
        "[ollama_call] model=%s prompt_len=%d slim_len=%d q=%r",
        model, len(prompt), len(slim), question[:80],
    )

    try:
        resp = requests.post(url, json=payload, timeout=timeout)
    except requests.exceptions.ConnectionError as exc:
        raise RuntimeError(
            f"Không kết nối được Ollama tại {base}. "
            f"Chạy: ollama serve | pull: ollama pull {model}"
        ) from exc
    except requests.exceptions.Timeout:
        elapsed = round(time.time() - t0, 1)
        print(f"[ollama_timeout] elapsed={elapsed}s model={model}", flush=True)
        logger.warning("[ollama_timeout] elapsed=%.1fs model=%s — dùng fallback", elapsed, model)
        raise RuntimeError(f"Ollama timeout {timeout}s — fallback rule-based")

    elapsed = round(time.time() - t0, 1)
    print(
        f"[ollama_raw] status={resp.status_code} seconds={elapsed} model={model} "
        f"raw={resp.text[:500]}",
        flush=True,
    )

    if resp.status_code != 200:
        logger.error("[ollama_error] HTTP %d model=%s raw=%s", resp.status_code, model, resp.text[:400])
        raise RuntimeError(f"Ollama HTTP {resp.status_code}: {resp.text[:200]}")

    data = resp.json()
    raw  = (data.get("response") or "").strip()

    if not raw:
        logger.warning(
            "[ollama_empty] model=%s keys=%s raw_text=%s",
            model, list(data.keys()), resp.text[:300],
        )
        print(
            f"[ollama_empty] model={model} keys={list(data.keys())} raw={resp.text[:300]}",
            flush=True,
        )
        raise RuntimeError(f"[ollama_empty] response rỗng — model={model}")

    print(f"[ollama_done] seconds={elapsed} chars={len(raw)} preview={raw[:200]}", flush=True)
    logger.info("[ollama_done] seconds=%.1f eval_count=%s model=%s", elapsed, data.get("eval_count", "?"), model)

    # Phát hiện instruction echo — Qwen lặp lại prompt thay vì sinh nội dung
    if _is_bad_ollama_response(raw):
        print(f"[ollama_bad] instruction echo hoặc quá ngắn: {raw[:120]}", flush=True)
        logger.warning("[ollama_bad] bad response (echo/short), raising for fallback: %r", raw[:120])
        raise RuntimeError("[ollama_bad] response không hợp lệ — dùng fallback rule-based")

    result = _parse_llm_response(raw)

    # suggested_questions luôn có nội dung
    if not result.get("suggested_questions"):
        result["suggested_questions"] = _default_suggested(role)

    result["source"] = f"ollama:{model}"
    return result


# ─── OpenAI backend ───────────────────────────────────────────────────────────

def _ask_openai(question: str, context: str, role: str) -> dict:
    """Gọi OpenAI ChatCompletion (COPILOT_MODE=openai)."""
    if not OPENAI_API_KEY:
        raise RuntimeError("OPENAI_API_KEY chưa cấu hình trong .env.")

    from openai import OpenAI

    client       = OpenAI(api_key=OPENAI_API_KEY)
    role_label   = "quản lý" if role == "admin" else "kế toán"
    user_content = f"{context}\n\nCâu hỏi của {role_label}: {question}\n\n{JSON_INSTRUCTION}"

    logger.info("[copilot/openai] model=%s question=%r", OPENAI_MODEL, question[:80])

    response = client.chat.completions.create(
        model=OPENAI_MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user",   "content": user_content},
        ],
        max_tokens=1024,
        temperature=0.2,
        response_format={"type": "text"},
    )
    raw = response.choices[0].message.content or ""
    logger.info("[copilot/openai] tokens=%s", response.usage.total_tokens if response.usage else "?")

    result = _parse_llm_response(raw)
    result["source"] = f"openai:{OPENAI_MODEL}"
    return result


# ─── Claude (Anthropic) backend ───────────────────────────────────────────────

def _ask_claude(question: str, context: str, role: str) -> dict:
    """Gọi Anthropic Claude (COPILOT_MODE=claude)."""
    if not ANTHROPIC_API_KEY:
        raise RuntimeError("ANTHROPIC_API_KEY chưa cấu hình trong .env.")

    import anthropic

    client       = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    role_label   = "quản lý" if role == "admin" else "kế toán"
    user_content = f"{context}\n\nCâu hỏi của {role_label}: {question}\n\n{JSON_INSTRUCTION}"

    logger.info("[copilot/claude] model=%s question=%r", CLAUDE_MODEL, question[:80])

    msg = client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=1024,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_content}],
    )
    raw = msg.content[0].text if msg.content else ""
    logger.info("[copilot/claude] stop_reason=%s", msg.stop_reason)

    result = _parse_llm_response(raw)
    result["source"] = f"claude:{CLAUDE_MODEL}"
    return result


# ─── Local fine-tuned model backend ──────────────────────────────────────────

_local_pipe = None


def _load_local_model():
    global _local_pipe
    if _local_pipe is not None:
        return _local_pipe
    model_path = Path(COPILOT_MODEL_DIR)
    if not model_path.exists():
        raise RuntimeError(
            f"Local model không tồn tại tại {COPILOT_MODEL_DIR}. "
            "Chạy scripts/finetune_copilot.py trước."
        )
    import torch
    from transformers import pipeline
    logger.info("[copilot/local] loading model from %s", COPILOT_MODEL_DIR)
    _local_pipe = pipeline(
        "text-generation",
        model=COPILOT_MODEL_DIR,
        tokenizer=COPILOT_MODEL_DIR,
        device_map="auto",
        torch_dtype=torch.bfloat16,
    )
    return _local_pipe


def _ask_local(question: str, context: str, role: str) -> dict:
    """Chạy inference với local Mistral/LLaMA fine-tuned."""
    pipe   = _load_local_model()
    prompt = (
        f"<s>[INST] {SYSTEM_PROMPT}\n\n{context}\n\n"
        f"Câu hỏi: {question}\n\n{JSON_INSTRUCTION} [/INST]"
    )
    logger.info("[copilot/local] prompt_len=%d", len(prompt))
    out = pipe(prompt, max_new_tokens=512, do_sample=False, temperature=1.0)
    raw = out[0]["generated_text"][len(prompt):].strip()
    result = _parse_llm_response(raw)
    result["source"] = "local"
    return result


# ─── Fallback khi LLM không khả dụng ────────────────────────────────────────

def _default_suggested(role: str) -> list[str]:
    if role == "admin":
        return [
            "Khách hàng nào rủi ro cao nhất hiện tại?",
            "Tổng expected loss và phân phối rủi ro?",
            "Cảnh báo nào cần xử lý ngay hôm nay?",
        ]
    return [
        "Hôm nay tôi nên ưu tiên xử lý KH nào?",
        "Khách hàng nào quá hạn trên 60 ngày?",
        "Gợi ý hành động thu hồi cho top 3 KH nguy kịch?",
    ]


def _fallback_answer(
    question: str,
    df: pd.DataFrame,
    latest: pd.DataFrame,
    role: str,
    display_year: int,
) -> dict:
    """
    Local Risk Engine — phân tích trực tiếp từ mart data khi LLM không khả dụng.
    Nhận biết intent LOW_RISK và trả kết quả sort ASC thay vì DESC.
    """
    total_out = float(latest["outstanding"].sum()) if "outstanding" in latest.columns else 0.0
    n_kh      = len(latest)
    risk_col  = "risk_score_100" if "risk_score_100" in latest.columns else None
    high_risk = int((latest[risk_col] >= 70).sum()) if risk_col else 0
    critical  = int((latest[risk_col] >= 85).sum()) if risk_col else 0

    q = question.lower()

    # ── LOW_RISK intent: sort ASC, lấy tên cụ thể từ nsmallest() ─────────────
    if _is_low_risk_intent(q):
        # Guard: cần cột risk_score và ít nhất 1 KH
        if not risk_col or n_kh == 0:
            logger.warning("[local_mart] low_risk: thiếu cột risk_score_100 hoặc không có dữ liệu KH")
            return {
                "answer":              "Chưa đủ dữ liệu để xác định khách hàng rủi ro thấp nhất. Vui lòng cập nhật mart.",
                "items":               [],
                "has_action":          False,
                "suggested_questions": _default_suggested(role),
                "source":              "Local Risk Engine:low_risk",
            }

        # Sort ASC — điểm thấp nhất = an toàn nhất
        top5    = latest.nsmallest(min(5, n_kh), risk_col)
        rows    = list(top5.iterrows())
        r1      = rows[0][1]                     # hàng đầu = rủi ro thấp nhất
        name1   = _safe_name(r1)
        score1  = int(r1.get(risk_col, 0))

        has_debt = "outstanding" in r1.index and not pd.isna(r1.get("outstanding"))
        debt1    = _fmt_bn(float(r1["outstanding"])) if has_debt else None

        # Câu trả lời đúng format người dùng yêu cầu
        answer = (
            f"Khách hàng rủi ro thấp nhất là {name1} với risk score {score1}/100. "
            f"Điểm càng thấp càng an toàn."
        )
        if debt1:
            answer += f" Tổng dư nợ: {debt1}."

        # Items: top 5 an toàn nhất
        items = [
            {
                "label": f"#{i + 1} {_safe_name(r)}",
                "value": f"Risk {int(r.get(risk_col, 0))}/100",
            }
            for i, (_, r) in enumerate(rows)
        ]

        logger.info(
            "[local_mart] low_risk: top1=%s score=%d n_rows=%d",
            name1, score1, len(rows),
        )
        print(
            f"[low_risk_fallback] name={name1!r} score={score1} items={len(items)}",
            flush=True,
        )
        return {
            "answer":              answer,
            "items":               items,
            "has_action":          False,
            "suggested_questions": [
                "Khách hàng nào rủi ro cao nhất hiện tại?",
                "Phân phối rủi ro toàn danh mục?",
                "Tổng dư nợ và expected loss?",
            ],
            "source": "Local Risk Engine:low_risk",
        }

    # ── HIGH_RISK / tổng quan (mặc định) ──────────────────────────────────────
    top_risk_str = ""
    if risk_col and n_kh > 0:
        top_r  = latest.nlargest(1, risk_col).iloc[0]
        score  = int(top_r.get(risk_col, 0))
        out    = (
            _fmt_bn(float(top_r["outstanding"]))
            if "outstanding" in top_r and not pd.isna(top_r.get("outstanding"))
            else "N/A"
        )
        top_risk_str = f" KH rủi ro cao nhất: {_safe_name(top_r)} (điểm {score}/100, nợ {out})."

    top_out_str = ""
    if "outstanding" in latest.columns and n_kh > 0:
        top_o = latest.nlargest(1, "outstanding").iloc[0]
        top_out_str = f" Dư nợ lớn nhất: {_safe_name(top_o)} ({_fmt_bn(float(top_o['outstanding']))})."

    answer = (
        f"[Năm {display_year}] Tổng công nợ: {_fmt_bn(total_out)}, {n_kh} KH — "
        f"rủi ro cao (≥70): {high_risk}, nguy kịch (≥85): {critical}."
        f"{top_risk_str}{top_out_str}"
    )

    logger.info("[local_mart] fallback answer: kh=%d high=%d critical=%d", n_kh, high_risk, critical)

    return {
        "answer":              answer,
        "items": [
            {"label": "Tổng dư nợ chưa thu", "value": _fmt_bn(total_out)},
            {"label": "Số khách hàng",        "value": str(n_kh)},
            {"label": "KH rủi ro cao (≥70)",  "value": str(high_risk)},
            {"label": "KH nguy kịch (≥85)",   "value": str(critical)},
        ],
        "has_action":          high_risk > 0,
        "suggested_questions": _default_suggested(role),
        "source":              "Local Risk Engine",
    }


# ─── Public entry point ───────────────────────────────────────────────────────

def ask_copilot_llm(
    question: str,
    df: pd.DataFrame,
    latest: pd.DataFrame,
    role: str,
    display_year: int,
    alerts: Optional[list] = None,
    tasks:  Optional[list] = None,
    companies: Optional[list] = None,
) -> dict:
    """
    Entry point duy nhất cho /copilot/ask-v2.

    Flow:
      build_financial_context() → _compact_context() → LLM backend → parse → return

    Args:
        df:        Full mart DataFrame (all history months).
        latest:    Latest per-customer snapshot (risk_score_100, outstanding, action_suggestion…).
        companies: [{company_id, ...}] — multi-company cho SuperAdmin.

    Returns:
        {answer, items, has_action, suggested_questions, source}
    """
    context = build_financial_context(df, latest, role, display_year, alerts, tasks, companies)
    n_co    = len(companies) if companies else 1

    logger.info(
        "[copilot] mode=%s role=%s companies=%d context_len=%d question=%r",
        COPILOT_MODE, role, n_co, len(context), question[:80],
    )

    # LOW_RISK: bypass LLM hoàn toàn — dùng nsmallest() trực tiếp trên DataFrame.
    # Ollama nhận "Thấp <40: 223 KH" từ context và trả aggregate sai,
    # trong khi rule-based trả tên cụ thể từ nsmallest().
    if _is_low_risk_intent(question.lower()):
        logger.info("[copilot] LOW_RISK intent detected — bypass LLM, dùng rule-based nsmallest()")
        result = _fallback_answer(question, df, latest, role, display_year)
        if not result.get("suggested_questions"):
            result["suggested_questions"] = _default_suggested(role)
        return result

    try:
        if COPILOT_MODE == "ollama":
            result = _ask_ollama(question, context, role)
        elif COPILOT_MODE == "openai":
            result = _ask_openai(question, context, role)
        elif COPILOT_MODE == "claude":
            result = _ask_claude(question, context, role)
        elif COPILOT_MODE == "local":
            result = _ask_local(question, context, role)
        else:
            raise ValueError(
                f"COPILOT_MODE không hợp lệ: '{COPILOT_MODE}'. "
                "Dùng: ollama | openai | claude | local"
            )

        logger.info("[copilot] success source=%s answer_len=%d", result.get("source"), len(result.get("answer", "")))

    except Exception as exc:
        logger.error("[copilot] LLM failed (%s: %s) → Local Risk Engine", type(exc).__name__, exc)
        result = _fallback_answer(question, df, latest, role, display_year)

    if not result.get("suggested_questions"):
        result["suggested_questions"] = _default_suggested(role)

    return result

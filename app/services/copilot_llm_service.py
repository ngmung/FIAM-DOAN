"""
app/services/copilot_llm_service.py
LLM-powered AI Copilot — hỗ trợ 3 mode qua biến môi trường COPILOT_MODE:

  openai  → gọi OpenAI GPT-3.5-turbo (mặc định, miễn phí tier)
  claude  → gọi Anthropic Claude API
  local   → dùng model fine-tuned local (cần GPU ≥ 16GB)

Response luôn trả về dict:
  {answer, items, has_action, suggested_questions, source}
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

COPILOT_MODE = os.getenv("COPILOT_MODE", "openai")  # openai | claude | local

# OpenAI
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL   = os.getenv("OPENAI_MODEL", "gpt-3.5-turbo")

# Anthropic Claude
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL      = os.getenv("COPILOT_CLAUDE_MODEL", "claude-haiku-4-5-20251001")

# Local fine-tuned model
COPILOT_MODEL_DIR = os.getenv("COPILOT_MODEL_DIR", str(ROOT / "models" / "copilot_finetuned"))

SYSTEM_PROMPT = (
    "Bạn là AI Copilot FIAM — chuyên gia phân tích công nợ doanh nghiệp Việt Nam. "
    "Luôn trả lời bằng tiếng Việt, ngắn gọn, trọng tâm, dựa vào dữ liệu được cung cấp. "
    "Đề xuất hành động cụ thể khi cần. Không bịa số liệu ngoài ngữ cảnh."
)

JSON_INSTRUCTION = (
    "Trả lời ĐÚNG định dạng JSON sau (không thêm text ngoài JSON):\n"
    "{\n"
    '  "answer": "Trả lời ngắn gọn 2-5 câu, có số liệu cụ thể từ dữ liệu",\n'
    '  "items": [{"label": "Tên chỉ số", "value": "Giá trị"}],\n'
    '  "has_action": true,\n'
    '  "suggested_questions": ["Câu hỏi follow-up 1", "Câu hỏi 2", "Câu hỏi 3"]\n'
    "}\n"
    "Quy tắc: items tối đa 5 phần tử. has_action=true khi câu trả lời gợi ý tạo task/liên hệ KH."
)

# ─── helpers ─────────────────────────────────────────────────────────────────

def _fmt_bn(v: float) -> str:
    if v >= 1e9:
        return f"{v / 1e9:.2f} tỷ"
    if v >= 1e6:
        return f"{v / 1e6:.0f} triệu"
    return f"{v:,.0f} đ"


def _safe_name(row: Any) -> str:
    n = row.get("customer_name", None)
    if n is None or (isinstance(n, float) and pd.isna(n)):
        return f"KH-{row['customer_id']}"
    s = str(n).strip()
    return s if s else f"KH-{row['customer_id']}"


# ─── context builder ─────────────────────────────────────────────────────────

def build_context(
    df: pd.DataFrame,
    latest: pd.DataFrame,
    role: str,
    display_year: int,
    alerts: Optional[list] = None,
    tasks: Optional[list] = None,
    companies: Optional[list] = None,
) -> str:
    """
    Xây dựng chuỗi ngữ cảnh dữ liệu công ty để inject vào prompt LLM.
    Hỗ trợ multi-company: truyền companies=[{company_id, ...}, ...] để hiện phạm vi quản lý.
    """
    n_companies = len(companies) if companies else 1
    scope_label = (
        f"TỔNG HỢP {n_companies} CÔNG TY" if n_companies > 1 else "CÔNG TY"
    )
    lines: list[str] = [
        f"=== DỮ LIỆU {scope_label} (năm {display_year}, cập nhật mới nhất) ==="
    ]

    # Danh sách công ty (chỉ hiển thị khi có nhiều hơn 1)
    if companies and n_companies > 1:
        ids_str = ", ".join(c.get("company_id", "?") for c in companies)
        lines.append(f"Phạm vi quản lý: {n_companies} công ty [{ids_str}]")

    # KPI tổng quan
    total_out   = float(latest["outstanding"].sum())   if "outstanding" in latest.columns else 0.0
    total_sales = float(df["total_sales"].sum())        if "total_sales"  in df.columns    else 0.0
    n_kh        = len(latest)
    lines.append(f"Tổng dư nợ chưa thu: {_fmt_bn(total_out)}")
    lines.append(f"Tổng doanh thu tích lũy: {_fmt_bn(total_sales)}")
    lines.append(f"Số khách hàng: {n_kh}")

    # Risk distribution
    if "risk_score_100" in latest.columns:
        high_risk = int((latest["risk_score_100"] >= 70).sum())
        critical  = int((latest["risk_score_100"] >= 85).sum())
        lines.append(f"KH rủi ro cao (≥70 điểm): {high_risk}, nguy kịch (≥85 điểm): {critical}")

    # Top 3 dư nợ
    if "outstanding" in latest.columns and n_kh > 0:
        top3 = latest.nlargest(3, "outstanding")
        lines.append("Top 3 KH dư nợ cao nhất:")
        for i, (_, row) in enumerate(top3.iterrows()):
            risk_str = (
                f", risk {int(row['risk_score_100'])}/100"
                if "risk_score_100" in row and not pd.isna(row["risk_score_100"])
                else ""
            )
            lines.append(
                f"  {i + 1}. {_safe_name(row)}: {_fmt_bn(float(row['outstanding']))}{risk_str}"
            )

    # Quá hạn
    if "collection_gap" in latest.columns:
        overdue_df = latest[latest["collection_gap"] > 0].sort_values(
            "collection_gap", ascending=False
        )
        if not overdue_df.empty:
            lines.append(f"Tổng số KH quá hạn: {len(overdue_df)} KH")
            for _, row in overdue_df.head(3).iterrows():
                out_str = (
                    f", nợ {_fmt_bn(float(row['outstanding']))}"
                    if "outstanding" in row and not pd.isna(row.get("outstanding", None))
                    else ""
                )
                lines.append(
                    f"  • {_safe_name(row)}: {int(row['collection_gap'])} ngày quá hạn{out_str}"
                )

    # Xu hướng thu tiền
    if "total_payment" in df.columns and "month" in df.columns:
        monthly = df.groupby("month")["total_payment"].sum().sort_index()
        if len(monthly) >= 2:
            last_v = float(monthly.iloc[-1])
            prev_v = float(monthly.iloc[-2])
            pct    = (last_v - prev_v) / max(prev_v, 1) * 100
            direction = "TĂNG" if pct > 0 else "GIẢM"
            lines.append(
                f"Xu hướng thu tiền tháng mới: {direction} {abs(pct):.1f}% "
                f"({_fmt_bn(last_v)} vs {_fmt_bn(prev_v)} tháng trước)"
            )

    # Alerts đang mở
    if alerts:
        open_alerts = [a for a in alerts if a.get("status") != "resolved"]
        if open_alerts:
            lines.append(f"Cảnh báo đang mở: {len(open_alerts)}")
            for a in open_alerts[:3]:
                msg = a.get("message") or a.get("title") or ""
                lines.append(f"  ⚠ {msg}")

    # Tasks đang mở
    if tasks:
        pending = [t for t in tasks if t.get("state") in ("todo", "in_progress")]
        if pending:
            lines.append(f"Việc đang xử lý: {len(pending)}")
            for t in pending[:3]:
                lines.append(f"  □ {t.get('title', '')} [{t.get('priority', '')}]")

    # Role hint
    if role == "admin":
        lines.append(
            "\n[Vai trò người hỏi: Quản lý — quyền xem toàn bộ, giao việc, xuất báo cáo, "
            "phê duyệt chiến lược thu hồi]"
        )
    else:
        lines.append(
            "\n[Vai trò người hỏi: Kế toán — tập trung thu hồi công nợ, nhắc nợ KH, "
            "cập nhật trạng thái thanh toán]"
        )

    return "\n".join(lines)


# ─── JSON response parser ────────────────────────────────────────────────────

def _parse_llm_response(raw: str) -> dict:
    """
    Parse JSON từ LLM raw output.
    Fallback về plain-text nếu model không trả đúng JSON.
    """
    # Tìm JSON block (có thể có markdown ```json ... ```)
    cleaned = re.sub(r"```(?:json)?", "", raw).strip()
    json_match = re.search(r"\{[\s\S]*\}", cleaned)

    if json_match:
        try:
            data = json.loads(json_match.group())
            items = [
                {"label": str(it.get("label", "")), "value": str(it.get("value", ""))}
                for it in (data.get("items") or [])
                if it.get("label")
            ][:5]
            return {
                "answer":              str(data.get("answer", raw[:600])).strip(),
                "items":               items,
                "has_action":          bool(data.get("has_action", False)),
                "suggested_questions": [
                    str(q) for q in (data.get("suggested_questions") or [])
                ][:3],
            }
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            logger.warning("[copilot] JSON parse failed: %s", exc)

    # Fallback: plain text
    action_keywords = ["tạo task", "tạo việc", "liên hệ ngay", "gọi ngay", "cần xử lý", "ưu tiên"]
    has_action = any(kw in raw.lower() for kw in action_keywords)
    return {
        "answer":              raw.strip()[:800],
        "items":               [],
        "has_action":          has_action,
        "suggested_questions": [],
    }


# ─── OpenAI backend ──────────────────────────────────────────────────────────

def _ask_openai(question: str, context: str, role: str) -> dict:
    """
    Gọi OpenAI ChatCompletion API (GPT-3.5-turbo hoặc GPT-4o-mini).
    Yêu cầu: pip install openai
    """
    if not OPENAI_API_KEY:
        raise RuntimeError(
            "OPENAI_API_KEY chưa được cấu hình trong .env. "
            "Đăng ký tại https://platform.openai.com/api-keys"
        )

    from openai import OpenAI  # pip install openai>=1.0

    client = OpenAI(api_key=OPENAI_API_KEY)

    user_content = (
        f"{context}\n\n"
        f"Câu hỏi của {'quản lý' if role == 'admin' else 'kế toán'}: {question}\n\n"
        f"{JSON_INSTRUCTION}"
    )

    logger.info("[copilot/openai] model=%s question=%r", OPENAI_MODEL, question[:80])

    response = client.chat.completions.create(
        model=OPENAI_MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user",   "content": user_content},
        ],
        max_tokens=1024,
        temperature=0.3,
        response_format={"type": "text"},  # dùng "json_object" nếu model hỗ trợ
    )

    raw = response.choices[0].message.content or ""
    logger.info("[copilot/openai] tokens_used=%s", response.usage.total_tokens if response.usage else "?")

    result = _parse_llm_response(raw)
    result["source"] = f"openai:{OPENAI_MODEL}"
    return result


# ─── Claude (Anthropic) backend ──────────────────────────────────────────────

def _ask_claude(question: str, context: str, role: str) -> dict:
    """
    Gọi Anthropic Claude API.
    Yêu cầu: pip install anthropic
    """
    if not ANTHROPIC_API_KEY:
        raise RuntimeError(
            "ANTHROPIC_API_KEY chưa được cấu hình trong .env. "
            "Lấy key tại https://console.anthropic.com/"
        )

    import anthropic  # pip install anthropic

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    user_content = (
        f"{context}\n\n"
        f"Câu hỏi của {'quản lý' if role == 'admin' else 'kế toán'}: {question}\n\n"
        f"{JSON_INSTRUCTION}"
    )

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
    """
    Chạy inference với local Mistral/LLaMA fine-tuned bằng LoRA.
    """
    pipe = _load_local_model()
    prompt = (
        f"<s>[INST] {SYSTEM_PROMPT}\n\n"
        f"{context}\n\n"
        f"Câu hỏi: {question}\n\n"
        f"{JSON_INSTRUCTION} [/INST]"
    )
    logger.info("[copilot/local] running inference, prompt_len=%d", len(prompt))
    out = pipe(prompt, max_new_tokens=512, do_sample=False, temperature=1.0)
    raw = out[0]["generated_text"][len(prompt):].strip()

    result = _parse_llm_response(raw)
    result["source"] = "local"
    return result


# ─── fallback khi LLM không khả dụng ────────────────────────────────────────

def _default_suggested(role: str) -> list[str]:
    if role == "admin":
        return [
            "Khách hàng nào rủi ro cao nhất?",
            "Tổng quan công nợ toàn công ty?",
            "Cảnh báo nào cần xử lý gấp?",
        ]
    return [
        "Hôm nay tôi nên xử lý khách hàng nào?",
        "Khách hàng nào quá hạn cần gọi ngay?",
        "Việc nào đang quá hạn?",
    ]


def _fallback_answer(
    question: str,
    df: pd.DataFrame,
    latest: pd.DataFrame,
    role: str,
    display_year: int,
) -> dict:
    """Trả lời cơ bản từ dữ liệu mart khi LLM không khả dụng."""
    total_out = float(latest["outstanding"].sum()) if "outstanding" in latest.columns else 0.0
    n_kh      = len(latest)
    risk_col  = "risk_score_100" if "risk_score_100" in latest.columns else None
    high_risk = int((latest[risk_col] >= 70).sum()) if risk_col else 0

    top_name = ""
    if "outstanding" in latest.columns and n_kh > 0:
        top_row  = latest.nlargest(1, "outstanding").iloc[0]
        top_name = f" KH dư nợ cao nhất: {_safe_name(top_row)} ({_fmt_bn(float(top_row['outstanding']))})."

    answer = (
        f"[Dữ liệu năm {display_year}] "
        f"Tổng công nợ: {_fmt_bn(total_out)}, {n_kh} KH, {high_risk} KH rủi ro cao (≥70).{top_name} "
        "⚠ LLM chưa khả dụng — kiểm tra COPILOT_MODE và API key trong .env."
    )
    return {
        "answer": answer,
        "items": [
            {"label": "Tổng dư nợ chưa thu", "value": _fmt_bn(total_out)},
            {"label": "Số khách hàng",        "value": str(n_kh)},
            {"label": "KH rủi ro cao (≥70)",  "value": str(high_risk)},
        ],
        "has_action": high_risk > 0,
        "suggested_questions": _default_suggested(role),
    }


# ─── public entry point ──────────────────────────────────────────────────────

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
    Tự động chọn backend theo COPILOT_MODE, fallback nếu lỗi.

    Args:
        companies: list of {company_id, ...} — truyền khi admin quản lý nhiều công ty.
    Returns:
        {answer, items, has_action, suggested_questions, source}
    """
    context = build_context(df, latest, role, display_year, alerts, tasks, companies)
    n_co = len(companies) if companies else 1
    logger.info(
        "[copilot] mode=%s role=%s companies=%d question=%r",
        COPILOT_MODE, role, n_co, question[:80],
    )

    try:
        if COPILOT_MODE == "openai":
            result = _ask_openai(question, context, role)
        elif COPILOT_MODE == "claude":
            result = _ask_claude(question, context, role)
        elif COPILOT_MODE == "local":
            result = _ask_local(question, context, role)
        else:
            raise ValueError(f"COPILOT_MODE không hợp lệ: '{COPILOT_MODE}'. Dùng: openai | claude | local")

        logger.info("[copilot] success source=%s", result.get("source"))

    except Exception as exc:
        logger.error("[copilot] LLM failed (%s: %s), using fallback", type(exc).__name__, exc)
        result = _fallback_answer(question, df, latest, role, display_year)
        result["source"] = f"fallback:{type(exc).__name__}"

    # Đảm bảo suggested_questions không rỗng
    if not result.get("suggested_questions"):
        result["suggested_questions"] = _default_suggested(role)

    return result

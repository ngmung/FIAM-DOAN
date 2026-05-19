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

# Focused system prompt cho intent-routed responses — ngắn hơn SYSTEM_PROMPT, không bias risk
_INTENT_SYSTEM_PROMPT = (
    "Bạn là trợ lý phân tích tài chính FIAM. "
    "Chỉ trả lời đúng câu hỏi của người dùng dựa trên context được cung cấp. "
    "Không tự mở rộng sang khách hàng rủi ro nếu câu hỏi không hỏi về rủi ro/khách hàng. "
    "Nếu thiếu dữ liệu, nói rõ chưa đủ dữ liệu. "
    "Trả lời ngắn gọn bằng tiếng Việt, ưu tiên số liệu cụ thể."
)

# System prompt cho explanation-only mode — LLM KHÔNG được tự chọn/xếp hạng
_EXPLANATION_SYSTEM_PROMPT = (
    "Bạn là trợ lý tài chính FIAM. "
    "Backend hệ thống đã xác định và xếp hạng khách hàng rủi ro bằng thuật toán cố định. "
    "Nhiệm vụ của bạn: diễn giải dữ liệu đã tính sẵn thành câu giải thích rõ ràng bằng tiếng Việt. "
    "TUYỆT ĐỐI không được tự phân tích lại, thay đổi xếp hạng, hoặc đề cập khách hàng khác. "
    "Chỉ giải thích lý do dựa trên các số liệu trong phần FACTS bên dưới. "
    "Nếu không có đủ dữ liệu trong FACTS, nói rõ thiếu dữ liệu — không hallucinate tên khách hàng."
)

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


# ─── DETERMINISTIC BACKEND HELPERS ───────────────────────────────────────────
# Các hàm này tính toán kết quả trực tiếp từ mart data — không để LLM tự suy luận.

def get_top_risk_customer(latest: pd.DataFrame) -> Optional[dict]:
    """
    Xác định KH rủi ro cao nhất theo ranking cố định:
      risk_score_100 DESC → collection_gap DESC → outstanding DESC

    Returns dict với structured facts, hoặc None nếu không đủ dữ liệu.
    Cùng data => cùng kết quả (deterministic).
    """
    risk_col = "risk_score_100" if "risk_score_100" in latest.columns else None
    if not risk_col or len(latest) == 0:
        return None

    sort_cols = [risk_col]
    ascending = [False]
    if "collection_gap" in latest.columns:
        sort_cols.append("collection_gap")
        ascending.append(False)
    if "outstanding" in latest.columns:
        sort_cols.append("outstanding")
        ascending.append(False)

    top = latest.sort_values(sort_cols, ascending=ascending).iloc[0]

    score   = int(top.get(risk_col, 0))
    overdue = int(top["collection_gap"]) if "collection_gap" in top.index and not pd.isna(top.get("collection_gap", None)) and top.get("collection_gap", 0) > 0 else 0
    debt    = float(top["outstanding"])  if "outstanding"    in top.index and not pd.isna(top.get("outstanding"))  else 0.0
    prob    = float(top["risk_probability"]) if "risk_probability" in top.index and not pd.isna(top.get("risk_probability")) else 0.0

    reasons: list[str] = []
    if score >= 85:
        reasons.append(f"Điểm rủi ro {score}/100 — nguy kịch (≥85)")
    elif score >= 70:
        reasons.append(f"Điểm rủi ro {score}/100 — cao (≥70)")
    else:
        reasons.append(f"Điểm rủi ro {score}/100")
    if overdue > 90:
        reasons.append(f"Quá hạn {overdue} ngày (nghiêm trọng, >90 ngày)")
    elif overdue > 60:
        reasons.append(f"Quá hạn {overdue} ngày")
    elif overdue > 0:
        reasons.append(f"Quá hạn {overdue} ngày")
    if debt > 0:
        reasons.append(f"Dư nợ {_fmt_bn(debt)}")
    if prob > 0.5:
        reasons.append(f"Xác suất vỡ nợ {prob * 100:.0f}%")

    action = _safe_str(top.get("action_suggestion", ""), 80)

    logger.debug(
        "[get_top_risk] name=%s score=%d overdue=%d debt=%s reasons=%d",
        _safe_name(top), score, overdue, _fmt_bn(debt), len(reasons),
    )
    return {
        "customer_name":      _safe_name(top),
        "risk_score":         score,
        "overdue_days":       overdue,
        "total_debt":         debt,
        "total_debt_fmt":     _fmt_bn(debt),
        "risk_probability":   prob,
        "reasons":            reasons,
        "action_suggestion":  action if action and action.lower() not in ("nan", "none", "") else "",
    }


def get_forecast_summary(df: pd.DataFrame, latest: pd.DataFrame) -> dict:
    """Tóm tắt doanh thu / thanh toán — thêm trend direction, payment_rate, confidence."""
    total_sales   = float(df["total_sales"].sum())     if "total_sales"   in df.columns     else 0.0
    total_payment = float(df["total_payment"].sum())   if "total_payment" in df.columns     else 0.0
    total_out     = float(latest["outstanding"].sum()) if "outstanding"   in latest.columns else 0.0

    trend: dict           = {}
    months_with_data: int = 0
    trend_direction       = "stable"   # "up" | "down" | "stable"

    if "total_sales" in df.columns and "month" in df.columns:
        monthly = df.groupby("month")["total_sales"].sum().sort_index()
        tail3   = monthly.tail(3)
        months_with_data = len(tail3)
        trend["monthly_sales"] = {str(m): float(v) for m, v in tail3.items()}
        if len(tail3) >= 2:
            chg = _pct_change(float(tail3.iloc[-1]), float(tail3.iloc[-2]))
            trend["change"] = chg
            try:
                pct_val = float(chg.replace("↑", "").replace("↓", "").replace("%", ""))
                if "↑" in chg and pct_val > 5:
                    trend_direction = "up"
                elif "↓" in chg and pct_val > 5:
                    trend_direction = "down"
            except (ValueError, AttributeError):
                pass

    payment_trend: dict = {}
    if "total_payment" in df.columns and "month" in df.columns:
        monthly_p = df.groupby("month")["total_payment"].sum().sort_index()
        tail3_p   = monthly_p.tail(3)
        if len(tail3_p) >= 2:
            chg_p = _pct_change(float(tail3_p.iloc[-1]), float(tail3_p.iloc[-2]))
            payment_trend["change"] = chg_p
            payment_trend["values"] = {str(m): float(v) for m, v in tail3_p.items()}

    payment_rate_pct = round(total_payment / total_sales * 100, 1) if total_sales > 0 else 0.0

    if months_with_data >= 3 and payment_rate_pct >= 70 and trend_direction != "down":
        confidence = "Cao"
    elif months_with_data >= 2 and payment_rate_pct >= 40:
        confidence = "Trung bình"
    else:
        confidence = "Thấp"

    # Predicted next-month value = average of last min(3, n) months
    predicted_next_month = 0.0
    predicted_next_month_fmt = "N/A"
    prediction_basis = ""
    last_month_label = ""
    if "total_sales" in df.columns and "month" in df.columns:
        monthly_all = df.groupby("month")["total_sales"].sum().sort_index()
        recent_n = min(3, len(monthly_all))
        if recent_n >= 2:
            predicted_next_month = float(monthly_all.tail(recent_n).mean())
            predicted_next_month_fmt = _fmt_bn(predicted_next_month)
            last_month_label = str(monthly_all.index[-1])
            prediction_basis = f"Trung bình doanh thu {recent_n} tháng gần nhất (đến {last_month_label})"

    return {
        "total_sales":               total_sales,
        "total_sales_fmt":           _fmt_bn(total_sales),
        "total_payment":             total_payment,
        "total_payment_fmt":         _fmt_bn(total_payment),
        "total_outstanding":         total_out,
        "total_outstanding_fmt":     _fmt_bn(total_out),
        "payment_rate_pct":          payment_rate_pct,
        "months_with_data":          months_with_data,
        "trend":                     trend,
        "payment_trend":             payment_trend,
        "trend_direction":           trend_direction,
        "confidence":                confidence,
        "predicted_next_month":      predicted_next_month,
        "predicted_next_month_fmt":  predicted_next_month_fmt,
        "prediction_basis":          prediction_basis,
        "last_month_label":          last_month_label,
    }


def get_debt_summary(latest: pd.DataFrame) -> dict:
    """Tổng hợp dư nợ và aging quá hạn — thêm overdue_pct, biggest_bucket."""
    total_out = float(latest["outstanding"].sum()) if "outstanding" in latest.columns else 0.0
    n_kh      = len(latest)

    aging: dict      = {}
    overdue_pct      = 0.0
    biggest_bucket   = ""
    biggest_bucket_n = 0

    if "collection_gap" in latest.columns and n_kh > 0:
        ov = latest[latest["collection_gap"] > 0]
        if not ov.empty:
            le_30  = int((ov["collection_gap"] <= 30).sum())
            b31_60 = int(((ov["collection_gap"] > 30) & (ov["collection_gap"] <= 60)).sum())
            b61_90 = int(((ov["collection_gap"] > 60) & (ov["collection_gap"] <= 90)).sum())
            gt_90  = int((ov["collection_gap"] > 90).sum())
            ov_amt = float(ov["outstanding"].sum()) if "outstanding" in ov.columns else 0.0

            aging = {
                "le_30":          le_30,
                "31_60":          b31_60,
                "61_90":          b61_90,
                "gt_90":          gt_90,
                "overdue_amount": ov_amt,
            }
            overdue_pct = round(ov_amt / total_out * 100, 1) if total_out > 0 else 0.0

            buckets = {">90 ngày": gt_90, "61–90 ngày": b61_90, "31–60 ngày": b31_60, "≤30 ngày": le_30}
            biggest_bucket, biggest_bucket_n = max(buckets.items(), key=lambda x: x[1])

    return {
        "total_outstanding":     total_out,
        "total_outstanding_fmt": _fmt_bn(total_out),
        "n_customers":           n_kh,
        "aging":                 aging,
        "overdue_pct":           overdue_pct,
        "biggest_bucket":        biggest_bucket,
        "biggest_bucket_n":      biggest_bucket_n,
    }


def get_critical_alerts(alerts: Optional[list]) -> list:
    """Trả danh sách alert đang mở — deterministic."""
    if not alerts:
        return []
    return [a for a in alerts if a.get("status") != "resolved"][:5]


def get_low_risk_customer(latest: pd.DataFrame, n: int = 5) -> Optional[dict]:
    """
    Top N KH rủi ro THẤP nhất — sort ASC theo risk_score_100.
    Deterministic: cùng data => cùng kết quả.
    """
    risk_col = "risk_score_100" if "risk_score_100" in latest.columns else None
    if not risk_col or len(latest) == 0:
        return None

    top_n = latest.nsmallest(min(n, len(latest)), risk_col)
    rows: list[dict] = []
    for _, row in top_n.iterrows():
        debt = float(row.get("outstanding", 0)) if not pd.isna(row.get("outstanding", None)) else 0.0
        rows.append({
            "customer_name": _safe_name(row),
            "risk_score":    int(row.get(risk_col, 0)),
            "total_debt":    debt,
            "total_debt_fmt": _fmt_bn(debt),
        })

    logger.debug("[get_low_risk] top1=%s score=%d n=%d", rows[0]["customer_name"], rows[0]["risk_score"], len(rows))
    return {
        "top_low_risk":  rows,
        "count":         len(rows),
        "lowest_score":  rows[0]["risk_score"] if rows else 0,
        "lowest_name":   rows[0]["customer_name"] if rows else "",
    }


def get_alert_summary(alerts: Optional[list]) -> dict:
    """Tổng hợp cảnh báo đang mở — deterministic."""
    if not alerts:
        return {"open_count": 0, "alerts": [], "has_critical": False}

    open_al = [a for a in alerts if a.get("status") != "resolved"]
    top5 = [
        {
            "title":    _safe_str(a.get("message") or a.get("title", ""), 80),
            "status":   a.get("status", ""),
            "severity": str(a.get("severity", a.get("level", ""))),
        }
        for a in open_al[:5]
    ]
    has_critical = any(
        str(a.get("severity", a.get("level", ""))).lower() in ("critical", "high", "cao", "nguy kịch")
        for a in open_al
    )
    logger.debug("[get_alert_summary] open=%d has_critical=%s", len(open_al), has_critical)
    return {"open_count": len(open_al), "alerts": top5, "has_critical": has_critical}


def get_task_summary(tasks: Optional[list]) -> dict:
    """Tổng hợp task đang chờ xử lý — deterministic."""
    if not tasks:
        return {"pending_count": 0, "tasks": []}

    pending = [t for t in tasks if t.get("state") in ("todo", "in_progress")]
    top5 = [
        {
            "title":    _safe_str(t.get("title", ""), 60),
            "priority": t.get("priority", ""),
            "state":    t.get("state", ""),
        }
        for t in pending[:5]
    ]
    logger.debug("[get_task_summary] pending=%d", len(pending))
    return {"pending_count": len(pending), "tasks": top5}


def get_expected_loss_summary(latest: pd.DataFrame) -> dict:
    """Expected loss = Σ(risk_probability × outstanding) — deterministic."""
    exp_loss = 0.0
    if "risk_probability" in latest.columns and "outstanding" in latest.columns:
        exp_loss = float(
            (latest["risk_probability"].fillna(0) * latest["outstanding"].fillna(0)).sum()
        )

    risk_col = "risk_score_100" if "risk_score_100" in latest.columns else None
    critical = int((latest[risk_col] >= 85).sum()) if risk_col else 0
    high     = int((latest[risk_col] >= 70).sum()) if risk_col else 0

    logger.debug("[get_expected_loss] exp_loss=%s critical=%d high=%d", _fmt_bn(exp_loss), critical, high)
    return {
        "expected_loss":      exp_loss,
        "expected_loss_fmt":  _fmt_bn(exp_loss),
        "critical_count":     critical,
        "high_risk_count":    high,
    }


def get_risk_distribution(latest: pd.DataFrame) -> dict:
    """Phân phối risk score theo 4 bucket — deterministic."""
    risk_col = "risk_score_100" if "risk_score_100" in latest.columns else None
    n = len(latest)
    if not risk_col or n == 0:
        return {"n_customers": 0, "critical": 0, "high": 0, "medium": 0, "low": 0}

    critical = int((latest[risk_col] >= 85).sum())
    high     = int(((latest[risk_col] >= 70) & (latest[risk_col] < 85)).sum())
    medium   = int(((latest[risk_col] >= 40) & (latest[risk_col] < 70)).sum())
    low      = int((latest[risk_col] < 40).sum())

    logger.debug("[get_risk_dist] n=%d crit=%d high=%d med=%d low=%d", n, critical, high, medium, low)
    return {"n_customers": n, "critical": critical, "high": high, "medium": medium, "low": low}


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


# ─── Intent keyword sets cho detect_intent() ─────────────────────────────────
_REVENUE_KW = frozenset({
    "doanh thu", "dự báo", "forecast", "tháng tới", "quý tới",
    "tăng trưởng", "revenue", "cashflow", "dòng tiền", "kế hoạch doanh thu",
    "doanh số", "bán hàng",
})
_RISK_CUSTOMER_KW = frozenset({
    "rủi ro", "risk", "nợ xấu", "điểm rủi ro", "cao nhất", "nguy hiểm",
    "nguy kịch", "score", "điểm số", "khách hàng rủi ro",
})
_DEBT_INTENT_KW = frozenset({
    "dư nợ", "công nợ", "phải thu", "quá hạn", "debt", "aging", "overdue",
})
_ALERT_INTENT_KW = frozenset({
    "cảnh báo", "alert", "xử lý gấp", "ưu tiên", "khẩn cấp",
})
_TASK_INTENT_KW = frozenset({
    "tạo việc", "task", "follow-up", "nhắc nhở", "thu hồi",
})
_EXPECTED_LOSS_KW = frozenset({
    "expected loss", "tổn thất kỳ vọng", "tổn thất dự báo",
    "expected", "loss dự kiến", "mất mát dự báo", "el ",
})


def detect_intent(question: str) -> str:
    """
    Nhận diện intent từ câu hỏi người dùng.
    Priority: expected_loss > revenue_forecast > risk_customer > debt > alerts > tasks > general.
    LOW_RISK được xử lý riêng bởi _is_low_risk_intent() trước khi gọi hàm này.
    """
    q = question.lower()

    if any(k in q for k in _EXPECTED_LOSS_KW):
        return "expected_loss"

    # Revenue/forecast — check trước risk để tránh "doanh thu cao nhất" bị nhận nhầm risk
    if any(k in q for k in _REVENUE_KW):
        if "khách hàng" in q and any(k in q for k in ("rủi ro", "nguy kịch", "risk")):
            return "risk_customer"
        return "revenue_forecast"

    if any(k in q for k in _RISK_CUSTOMER_KW):
        return "risk_customer"

    if any(k in q for k in _DEBT_INTENT_KW):
        return "debt"

    if any(k in q for k in _ALERT_INTENT_KW):
        return "alerts"

    if any(k in q for k in _TASK_INTENT_KW):
        return "tasks"

    return "general"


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


# ─── Intent-specific context builders ────────────────────────────────────────
# Mỗi hàm chỉ build context liên quan tới intent, tối đa ~1000-1200 ký tự.
# KHÔNG dump full JSON, KHÔNG đưa top-risk vào revenue context.

def build_revenue_context(df: pd.DataFrame, latest: pd.DataFrame, display_year: int) -> str:
    """Doanh thu, thanh toán, dự báo — KHÔNG có top risk customers."""
    parts = [f"[Doanh thu & Dự báo — Năm {display_year}]"]

    total_sales   = float(df["total_sales"].sum())   if "total_sales"   in df.columns      else 0.0
    total_payment = float(df["total_payment"].sum()) if "total_payment" in df.columns      else 0.0
    outstanding   = float(latest["outstanding"].sum()) if "outstanding" in latest.columns  else 0.0
    parts.append(
        f"DS tích lũy: {_fmt_bn(total_sales)} | Thu tiền: {_fmt_bn(total_payment)} | Dư nợ: {_fmt_bn(outstanding)}"
    )

    if "total_sales" in df.columns and "month" in df.columns:
        monthly = df.groupby("month")["total_sales"].sum().sort_index()
        tail3   = monthly.tail(3)
        if len(tail3) >= 2:
            trend = [f"{str(m)[-7:]}: {_fmt_bn(float(v))}" for m, v in tail3.items()]
            chg   = _pct_change(float(tail3.iloc[-1]), float(tail3.iloc[-2]))
            parts.append(f"DS 3 tháng: {' → '.join(trend)} ({chg})")

    if "total_payment" in df.columns and "month" in df.columns:
        monthly_p = df.groupby("month")["total_payment"].sum().sort_index()
        tail3_p   = monthly_p.tail(3)
        if len(tail3_p) >= 2:
            trend_p = [f"{str(m)[-7:]}: {_fmt_bn(float(v))}" for m, v in tail3_p.items()]
            chg_p   = _pct_change(float(tail3_p.iloc[-1]), float(tail3_p.iloc[-2]))
            parts.append(f"Thu tiền 3 tháng: {' → '.join(trend_p)} ({chg_p})")

    return "\n".join(parts)


def build_risk_context(df: pd.DataFrame, latest: pd.DataFrame, display_year: int) -> str:
    """Top 5 khách hàng rủi ro cao — chỉ dùng khi intent=risk_customer."""
    parts    = [f"[Khách hàng rủi ro — Năm {display_year}]"]
    risk_col = "risk_score_100" if "risk_score_100" in latest.columns else None
    n_kh     = len(latest)

    if not risk_col or n_kh == 0:
        return "\n".join(parts + ["Chưa có dữ liệu risk score."])

    critical = int((latest[risk_col] >= 85).sum())
    high     = int(((latest[risk_col] >= 70) & (latest[risk_col] < 85)).sum())
    parts.append(f"Nguy kịch ≥85: {critical} | Cao 70-84: {high}")

    top5 = latest.nlargest(min(5, n_kh), risk_col)
    parts.append("Top KH rủi ro:")
    for i, (_, row) in enumerate(top5.iterrows()):
        score  = int(row.get(risk_col, 0))
        out    = _fmt_bn(float(row["outstanding"])) if "outstanding" in row.index and not pd.isna(row.get("outstanding")) else "N/A"
        gap    = int(row["collection_gap"]) if "collection_gap" in row.index and not pd.isna(row.get("collection_gap", None)) and row.get("collection_gap", 0) > 0 else 0
        action = _safe_str(row.get("action_suggestion"), 50)
        parts.append(
            f"  {i+1}. {_safe_name(row)}: {score}/100 | Nợ:{out}"
            + (f" QH:{gap}d" if gap > 0 else "")
            + (f" → {action}" if action and action.lower() not in ("nan", "none", "") else "")
        )

    return "\n".join(parts)


def build_risk_explanation_context(facts: dict, display_year: int) -> str:
    """
    Context cho LLM để GIẢI THÍCH top risk customer đã được backend xác định.
    LLM không được tự chọn/xếp hạng — chỉ diễn giải facts đã có.
    """
    name    = facts["customer_name"]
    score   = facts["risk_score"]
    overdue = facts["overdue_days"]
    debt_fmt = facts["total_debt_fmt"]
    reasons  = facts["reasons"]
    action   = facts.get("action_suggestion", "")

    lines = [
        f"[FACTS — đã xác định bởi backend, năm {display_year}]",
        f"KHÁCH HÀNG RỦI RO CAO NHẤT: {name}",
        f"ĐIỂM RỦI RO: {score}/100",
        f"QUÁ HẠN: {overdue} ngày" if overdue > 0 else "QUÁ HẠN: 0 ngày (chưa quá hạn)",
        f"DƯ NỢ: {debt_fmt}",
    ]
    if reasons:
        lines.append("LÝ DO BACKEND XẾP HẠNG CAO NHẤT:")
        for r in reasons:
            lines.append(f"  - {r}")
    if action:
        lines.append(f"ĐỀ XUẤT HÀNH ĐỘNG: {action}")

    lines += [
        "",
        "YÊU CẦU: Viết 3-5 câu giải thích tại sao đây là khách hàng rủi ro cao nhất, "
        "trích dẫn đúng tên và số liệu từ FACTS ở trên. "
        "KHÔNG đề cập hay so sánh với khách hàng khác. "
        "KHÔNG thay đổi tên hoặc số liệu đã cho.",
    ]
    return "\n".join(lines)


def _build_deterministic_risk_answer(facts: dict, display_year: int) -> dict:
    """
    Câu trả lời hoàn toàn deterministic cho risk_customer intent.
    Dùng khi LLM fail hoặc không khả dụng — cùng facts => cùng output.
    """
    name     = facts["customer_name"]
    score    = facts["risk_score"]
    overdue  = facts["overdue_days"]
    debt_fmt = facts["total_debt_fmt"]
    reasons  = facts["reasons"]
    action   = facts.get("action_suggestion", "")

    lines = [f"Khách hàng rủi ro cao nhất hiện tại là {name} vì:"]
    for r in reasons:
        lines.append(f"- {r}")
    if action:
        lines.append(f"Đề xuất hành động: {action}.")

    items = [
        {"label": "Khách hàng",   "value": name},
        {"label": "Điểm rủi ro",  "value": f"{score}/100"},
        {"label": "Dư nợ",        "value": debt_fmt},
    ]
    if overdue > 0:
        items.append({"label": "Quá hạn", "value": f"{overdue} ngày"})

    logger.info("[deterministic_risk] name=%s score=%d overdue=%d", name, score, overdue)
    return {
        "answer":              "\n".join(lines),
        "items":               items[:5],
        "has_action":          True,
        "suggested_questions": [
            "Top 5 khách hàng rủi ro cao nhất là ai?",
            "Lịch sử thanh toán của khách hàng này thế nào?",
            "Gợi ý hành động thu hồi cụ thể cho khách hàng này?",
        ],
        "source": "deterministic:risk_engine",
    }


def build_debt_context(df: pd.DataFrame, latest: pd.DataFrame, display_year: int) -> str:
    """Dư nợ, aging quá hạn — KHÔNG bias sang risk score."""
    parts    = [f"[Dư nợ & Công nợ — Năm {display_year}]"]
    n_kh     = len(latest)
    total_out = float(latest["outstanding"].sum()) if "outstanding" in latest.columns else 0.0
    parts.append(f"Tổng dư nợ: {_fmt_bn(total_out)} | KH: {n_kh}")

    if "collection_gap" in latest.columns and n_kh > 0:
        ov = latest[latest["collection_gap"] > 0]
        if not ov.empty:
            b30  = int((ov["collection_gap"] <= 30).sum())
            b60  = int(((ov["collection_gap"] > 30) & (ov["collection_gap"] <= 60)).sum())
            b90  = int(((ov["collection_gap"] > 60) & (ov["collection_gap"] <= 90)).sum())
            b90p = int((ov["collection_gap"] > 90).sum())
            ov_amt = float(ov["outstanding"].sum()) if "outstanding" in ov.columns else 0.0
            parts.append(f"Aging: ≤30d:{b30} | 31-60d:{b60} | 61-90d:{b90} | >90d:{b90p}")
            parts.append(f"Nợ quá hạn tổng: {_fmt_bn(ov_amt)}")

    if "outstanding" in latest.columns and n_kh > 0:
        top3 = latest.nlargest(min(3, n_kh), "outstanding")
        parts.append("Top dư nợ lớn:")
        for i, (_, row) in enumerate(top3.iterrows()):
            gap = int(row.get("collection_gap", 0)) if not pd.isna(row.get("collection_gap", None)) else 0
            parts.append(f"  {i+1}. {_safe_name(row)}: {_fmt_bn(float(row.get('outstanding', 0)))} | QH:{gap}d")

    return "\n".join(parts)


def build_alert_context(alerts: Optional[list], tasks: Optional[list]) -> str:
    """Cảnh báo đang mở và việc ưu tiên."""
    parts = ["[Cảnh báo & Việc cần xử lý]"]

    if alerts:
        open_al = [a for a in alerts if a.get("status") != "resolved"]
        if open_al:
            parts.append(f"Cảnh báo đang mở ({len(open_al)}):")
            for a in open_al[:5]:
                msg = _safe_str(a.get("message") or a.get("title", ""), 80)
                parts.append(f"  ⚠ {msg}")

    if tasks:
        pending = [t for t in tasks if t.get("state") in ("todo", "in_progress")]
        if pending:
            parts.append(f"Việc chờ xử lý ({len(pending)}):")
            for t in pending[:5]:
                parts.append(f"  □ {_safe_str(t.get('title', ''), 60)} [{t.get('priority', '')}]")

    if len(parts) == 1:
        parts.append("Không có cảnh báo hoặc việc đang chờ.")

    return "\n".join(parts)


def build_task_context(tasks: Optional[list], latest: pd.DataFrame) -> str:
    """Task thu hồi và KH quá hạn cần ưu tiên."""
    parts = ["[Task & Follow-up]"]

    if tasks:
        pending = [t for t in tasks if t.get("state") in ("todo", "in_progress")]
        if pending:
            parts.append(f"Task chờ ({len(pending)}):")
            for t in pending[:5]:
                parts.append(
                    f"  □ {_safe_str(t.get('title', ''), 60)} | {t.get('priority', '')} | {t.get('state', '')}"
                )

    if "collection_gap" in latest.columns and len(latest) > 0:
        ov = latest[latest["collection_gap"] > 30]
        if not ov.empty:
            top3 = ov.nlargest(min(3, len(ov)), "collection_gap")
            parts.append("KH quá hạn ưu tiên:")
            for _, row in top3.iterrows():
                gap = int(row.get("collection_gap", 0))
                parts.append(f"  • {_safe_name(row)}: QH {gap}d | {_fmt_bn(float(row.get('outstanding', 0)))}")

    if len(parts) == 1:
        parts.append("Không có task đang chờ xử lý.")

    return "\n".join(parts)


def build_general_context(
    df: pd.DataFrame,
    latest: pd.DataFrame,
    display_year: int,
    alerts: Optional[list] = None,
) -> str:
    """KPI tóm tắt ngắn — KHÔNG bias sang top risk customers."""
    parts  = [f"[Tóm tắt FIAM — Năm {display_year}]"]
    n_kh   = len(latest)
    total_out   = float(latest["outstanding"].sum()) if "outstanding" in latest.columns else 0.0
    total_sales = float(df["total_sales"].sum())     if "total_sales"  in df.columns    else 0.0

    risk_col  = "risk_score_100" if "risk_score_100" in latest.columns else None
    high_risk = int((latest[risk_col] >= 70).sum()) if risk_col else 0

    parts.append(f"KH: {n_kh} | Dư nợ: {_fmt_bn(total_out)} | DS: {_fmt_bn(total_sales)}")
    if risk_col:
        parts.append(f"KH rủi ro cao (≥70): {high_risk}/{n_kh}")

    if "total_payment" in df.columns and "month" in df.columns:
        monthly = df.groupby("month")["total_payment"].sum().sort_index()
        tail2   = monthly.tail(2)
        if len(tail2) == 2:
            chg = _pct_change(float(tail2.iloc[-1]), float(tail2.iloc[-2]))
            if chg:
                parts.append(f"Thu tiền tháng gần nhất: {chg} so tháng trước")

    if alerts:
        open_al = [a for a in alerts if a.get("status") != "resolved"]
        if open_al:
            parts.append(f"Cảnh báo đang mở: {len(open_al)}")

    return "\n".join(parts)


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


def _build_ollama_prompt(question: str, slim: str, role_label: str, intent: str = "general") -> str:
    """
    Prompt cho Qwen 3B — plain Vietnamese text, intent-aware, không JSON.
    Dùng _INTENT_SYSTEM_PROMPT để tránh bias luôn nhắc top-risk.
    """
    data_block = f"Dữ liệu:\n{slim}\n\n" if slim.strip() else ""
    return (
        f"{_INTENT_SYSTEM_PROMPT}\n"
        "Trả lời trực tiếp bằng tiếng Việt. "
        "Không lặp câu hỏi. Không dùng markdown. Không viết JSON.\n\n"
        f"{data_block}"
        f"intent: {intent}\n"
        f"Câu hỏi ({role_label}): {question[:150]}\n\n"
        "Trả lời:"
    )


# ─── Ollama local LLM backend ─────────────────────────────────────────────────

def _ask_ollama(question: str, context: str, role: str, intent: str = "general") -> dict:
    """
    Gọi Ollama /api/generate — context đã được build theo intent, timeout 60s.
    context truyền vào đã là intent-specific (ngắn), không cần _slim_context nữa.
    """
    import time
    import requests

    model   = os.getenv("OLLAMA_MODEL",    "qwen2.5-coder:3b")
    base    = os.getenv("OLLAMA_BASE_URL", "http://ollama:11434")
    timeout = 60  # 60s — đủ cho 3B, không treo frontend quá lâu

    role_label = "quản lý" if role == "admin" else "kế toán"
    url        = f"{base}/api/generate"

    # context đã ngắn (intent-specific), chỉ trim hard nếu vượt 1200 ký tự
    slim   = context[:1200] if len(context) > 1200 else context
    prompt = _build_ollama_prompt(question, slim, role_label, intent)

    payload = {
        "model":  model,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0.2,   # hơi cao hơn 0.1 để câu trả lời tự nhiên hơn
            "top_p":       0.8,
            "num_predict": 400,   # đủ token cho câu trả lời hoàn chỉnh
            "num_ctx":     1024,
            "stop":        ["</s>", "<|im_end|>", "\n\n\n"],
        },
    }

    t0 = time.time()
    print(
        f"[ollama_call] url={url} model={model} timeout={timeout} intent={intent} prompt_len={len(prompt)}",
        flush=True,
    )
    logger.info(
        "[ollama_call] model=%s intent=%s prompt_len=%d context_len=%d q=%r",
        model, intent, len(prompt), len(slim), question[:80],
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

def _ask_openai(
    question: str,
    context: str,
    role: str,
    system_prompt_override: Optional[str] = None,
) -> dict:
    """Gọi OpenAI ChatCompletion (COPILOT_MODE=openai)."""
    if not OPENAI_API_KEY:
        raise RuntimeError("OPENAI_API_KEY chưa cấu hình trong .env.")

    from openai import OpenAI

    client       = OpenAI(api_key=OPENAI_API_KEY)
    sys_prompt   = system_prompt_override or SYSTEM_PROMPT
    role_label   = "quản lý" if role == "admin" else "kế toán"
    user_content = f"{context}\n\nCâu hỏi của {role_label}: {question}\n\n{JSON_INSTRUCTION}"

    logger.info("[copilot/openai] model=%s question=%r explanation_mode=%s",
                OPENAI_MODEL, question[:80], system_prompt_override is not None)

    response = client.chat.completions.create(
        model=OPENAI_MODEL,
        messages=[
            {"role": "system", "content": sys_prompt},
            {"role": "user",   "content": user_content},
        ],
        max_tokens=1024,
        temperature=0.1,
        response_format={"type": "text"},
    )
    raw = response.choices[0].message.content or ""
    logger.info("[copilot/openai] tokens=%s", response.usage.total_tokens if response.usage else "?")

    result = _parse_llm_response(raw)
    result["source"] = f"openai:{OPENAI_MODEL}"
    return result


# ─── Claude (Anthropic) backend ───────────────────────────────────────────────

def _ask_claude(
    question: str,
    context: str,
    role: str,
    system_prompt_override: Optional[str] = None,
) -> dict:
    """Gọi Anthropic Claude (COPILOT_MODE=claude)."""
    if not ANTHROPIC_API_KEY:
        raise RuntimeError("ANTHROPIC_API_KEY chưa cấu hình trong .env.")

    import anthropic

    client       = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    sys_prompt   = system_prompt_override or SYSTEM_PROMPT
    role_label   = "quản lý" if role == "admin" else "kế toán"
    user_content = f"{context}\n\nCâu hỏi của {role_label}: {question}\n\n{JSON_INSTRUCTION}"

    logger.info("[copilot/claude] model=%s question=%r explanation_mode=%s",
                CLAUDE_MODEL, question[:80], system_prompt_override is not None)

    msg = client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=1024,
        system=sys_prompt,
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
    intent: str = "general",
    alerts: Optional[list] = None,
    tasks: Optional[list] = None,
) -> dict:
    """
    Local Risk Engine — phân tích trực tiếp từ mart data khi LLM không khả dụng.
    Route theo intent để tránh luôn trả top-risk bất kể câu hỏi.
    """
    total_out = float(latest["outstanding"].sum()) if "outstanding" in latest.columns else 0.0
    n_kh      = len(latest)
    risk_col  = "risk_score_100" if "risk_score_100" in latest.columns else None
    high_risk = int((latest[risk_col] >= 70).sum()) if risk_col else 0
    critical  = int((latest[risk_col] >= 85).sum()) if risk_col else 0

    q = question.lower()

    # ── LOW_RISK intent: sort ASC, lấy tên cụ thể từ nsmallest() ─────────────
    if intent == "low_risk" or _is_low_risk_intent(q):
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

    # ── REVENUE_FORECAST ──────────────────────────────────────────────────────
    if intent == "revenue_forecast":
        total_sales   = float(df["total_sales"].sum())   if "total_sales"   in df.columns else 0.0
        total_payment = float(df["total_payment"].sum()) if "total_payment" in df.columns else 0.0

        trend_str = ""
        if "total_sales" in df.columns and "month" in df.columns:
            monthly = df.groupby("month")["total_sales"].sum().sort_index()
            tail3   = monthly.tail(3)
            if len(tail3) >= 2:
                trend_parts = [f"{str(m)[-7:]}: {_fmt_bn(float(v))}" for m, v in tail3.items()]
                chg         = _pct_change(float(tail3.iloc[-1]), float(tail3.iloc[-2]))
                trend_str   = f" Xu hướng: {' → '.join(trend_parts)} ({chg})."

        answer = (
            f"[Năm {display_year}] DS tích lũy: {_fmt_bn(total_sales)}, "
            f"thu tiền: {_fmt_bn(total_payment)}, dư nợ: {_fmt_bn(total_out)}.{trend_str}"
        )
        logger.info("[local_mart] revenue_forecast: sales=%s payment=%s", _fmt_bn(total_sales), _fmt_bn(total_payment))
        return {
            "answer":   answer,
            "items": [
                {"label": "DS tích lũy",    "value": _fmt_bn(total_sales)},
                {"label": "Thu tiền",       "value": _fmt_bn(total_payment)},
                {"label": "Dư nợ hiện tại", "value": _fmt_bn(total_out)},
            ],
            "has_action":          total_out > 0,
            "suggested_questions": [
                "Xu hướng thanh toán tháng gần nhất?",
                "Khách hàng nào dư nợ lớn nhất?",
                "Aging quá hạn hiện tại thế nào?",
            ],
            "source": "Local Risk Engine:revenue",
        }

    # ── DEBT ──────────────────────────────────────────────────────────────────
    if intent == "debt":
        aging_str = ""
        if "collection_gap" in latest.columns and n_kh > 0:
            ov = latest[latest["collection_gap"] > 0]
            if not ov.empty:
                b90p  = int((ov["collection_gap"] > 90).sum())
                ov_amt = float(ov["outstanding"].sum()) if "outstanding" in ov.columns else 0.0
                aging_str = f" Nợ quá hạn >90d: {b90p} KH, {_fmt_bn(ov_amt)}."

        answer = f"[Năm {display_year}] Tổng dư nợ: {_fmt_bn(total_out)}, {n_kh} KH.{aging_str}"
        logger.info("[local_mart] debt: total_out=%s", _fmt_bn(total_out))
        return {
            "answer":   answer,
            "items": [
                {"label": "Tổng dư nợ",    "value": _fmt_bn(total_out)},
                {"label": "Số khách hàng", "value": str(n_kh)},
            ],
            "has_action":          True,
            "suggested_questions": [
                "Aging quá hạn chi tiết?",
                "Khách hàng nào quá hạn trên 90 ngày?",
                "Cần thu hồi bao nhiêu trong tháng này?",
            ],
            "source": "Local Risk Engine:debt",
        }

    # ── ALERTS ────────────────────────────────────────────────────────────────
    if intent == "alerts":
        if alerts:
            open_al = [a for a in alerts if a.get("status") != "resolved"]
            if open_al:
                al_summary = "; ".join(
                    _safe_str(a.get("message") or a.get("title", ""), 60) for a in open_al[:3]
                )
                logger.info("[local_mart] alerts: open=%d", len(open_al))
                return {
                    "answer":   f"Có {len(open_al)} cảnh báo đang mở: {al_summary}",
                    "items":    [
                        {"label": f"Cảnh báo {i+1}", "value": _safe_str(a.get("message") or a.get("title", ""), 55)}
                        for i, a in enumerate(open_al[:3])
                    ],
                    "has_action":          True,
                    "suggested_questions": [
                        "Cảnh báo nào nguy cấp nhất?",
                        "Tạo task xử lý cảnh báo?",
                        "Khách hàng nào liên quan đến cảnh báo?",
                    ],
                    "source": "Local Risk Engine:alerts",
                }
        logger.info("[local_mart] alerts: không có cảnh báo mở")
        return {
            "answer":              "Không có cảnh báo nào đang mở.",
            "items":               [],
            "has_action":          False,
            "suggested_questions": _default_suggested(role),
            "source":              "Local Risk Engine:alerts",
        }

    # ── TASKS ─────────────────────────────────────────────────────────────────
    if intent == "tasks":
        if tasks:
            pending = [t for t in tasks if t.get("state") in ("todo", "in_progress")]
            if pending:
                task_summary = "; ".join(_safe_str(t.get("title", ""), 50) for t in pending[:3])
                logger.info("[local_mart] tasks: pending=%d", len(pending))
                return {
                    "answer":   f"Có {len(pending)} việc chờ xử lý: {task_summary}",
                    "items":    [
                        {
                            "label": _safe_str(t.get("title", ""), 40),
                            "value": f"{t.get('priority', '')} | {t.get('state', '')}",
                        }
                        for t in pending[:5]
                    ],
                    "has_action":          True,
                    "suggested_questions": [
                        "Việc nào ưu tiên nhất?",
                        "Cần tạo thêm task không?",
                        "KH nào cần follow-up gấp?",
                    ],
                    "source": "Local Risk Engine:tasks",
                }
        logger.info("[local_mart] tasks: không có task pending")
        return {
            "answer":              "Không có việc đang chờ xử lý.",
            "items":               [],
            "has_action":          False,
            "suggested_questions": _default_suggested(role),
            "source":              "Local Risk Engine:tasks",
        }

    # ── RISK_CUSTOMER: dùng get_top_risk_customer() để đảm bảo determinism ──────
    if intent == "risk_customer":
        facts = get_top_risk_customer(latest)
        if facts is None:
            logger.warning("[local_mart] risk_customer: thiếu dữ liệu risk_score_100")
            return {
                "answer":              "Chưa đủ dữ liệu để xác định khách hàng rủi ro cao nhất. Vui lòng cập nhật mart.",
                "items":               [],
                "has_action":          False,
                "suggested_questions": _default_suggested(role),
                "source":              "Local Risk Engine:no_data",
            }
        result = _build_deterministic_risk_answer(facts, display_year)
        # Thêm context tổng hợp vào items
        result["items"] = [
            {"label": "KH rủi ro cao nhất", "value": facts["customer_name"]},
            {"label": "Điểm rủi ro",        "value": f"{facts['risk_score']}/100"},
            {"label": "Dư nợ",              "value": facts["total_debt_fmt"]},
            {"label": "KH nguy kịch (≥85)", "value": str(critical)},
            {"label": "Tổng dư nợ",         "value": _fmt_bn(total_out)},
        ]
        result["source"] = "Local Risk Engine:risk"
        logger.info(
            "[local_mart] risk_customer deterministic: name=%s score=%d",
            facts["customer_name"], facts["risk_score"],
        )
        return result

    # ── GENERAL — tổng quan ngắn, KHÔNG bias sang top_risk ───────────────────
    answer = (
        f"[Năm {display_year}] Tổng công nợ: {_fmt_bn(total_out)}, {n_kh} KH — "
        f"rủi ro cao (≥70): {high_risk}, nguy kịch (≥85): {critical}."
    )

    logger.info("[local_mart] general fallback: kh=%d high=%d critical=%d", n_kh, high_risk, critical)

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


# ─── Analytical question detection ──────────────────────────────────────────
# Chỉ gọi LLM khi câu hỏi cần diễn giải/phân tích/xu hướng/đề xuất.
# Câu factual đơn giản → engine trả deterministic, không gọi Ollama.

_ANALYTICAL_KW = frozenset({
    "tại sao", "vì sao", "lý do", "nguyên nhân",
    "phân tích", "analyze", "why", "reason", "cause",
    "xu hướng", "trend",
    "giải thích", "diễn giải", "explain",
    "đề xuất chiến lược", "chiến lược thu hồi",
    "dự báo chi tiết", "so sánh", "compare",
})


def _is_analytical_question(question: str) -> bool:
    """True khi câu hỏi cần LLM giải thích/phân tích — không phải câu factual đơn giản."""
    q = question.lower()
    return any(kw in q for kw in _ANALYTICAL_KW)


# ─── Engine: compute structured facts ────────────────────────────────────────

def _engine_compute_facts(
    intent: str,
    df: pd.DataFrame,
    latest: pd.DataFrame,
    alerts: Optional[list],
    tasks: Optional[list],
    display_year: int,
) -> dict:
    """
    Tính structured facts từ engine cho intent đã biết.
    Source of truth — cùng data => cùng kết quả.
    LLM KHÔNG được tự tính lại các số liệu này.
    """
    if intent == "risk_customer":
        return {
            "top_customer":     get_top_risk_customer(latest),
            "risk_distribution": get_risk_distribution(latest),
            "expected_loss":    get_expected_loss_summary(latest),
        }
    if intent == "low_risk":
        return {"low_risk_customers": get_low_risk_customer(latest)}
    if intent == "revenue_forecast":
        return {"forecast": get_forecast_summary(df, latest)}
    if intent == "debt":
        return {"debt": get_debt_summary(latest)}
    if intent == "alerts":
        return {"alerts": get_alert_summary(alerts)}
    if intent == "tasks":
        return {"tasks": get_task_summary(tasks)}
    if intent == "expected_loss":
        exp  = get_expected_loss_summary(latest)
        contribs: list[dict] = []
        if "risk_probability" in latest.columns and "outstanding" in latest.columns:
            el       = latest["risk_probability"].fillna(0) * latest["outstanding"].fillna(0)
            total_el = float(el.sum())
            for idx in el.nlargest(3).index:
                row    = latest.loc[idx]
                el_val = float(el[idx])
                contribs.append({
                    "name":               _safe_name(row),
                    "expected_loss":      el_val,
                    "expected_loss_fmt":  _fmt_bn(el_val),
                    "pct_of_total":       round(el_val / total_el * 100, 1) if total_el > 0 else 0.0,
                    "risk_score":         int(row.get("risk_score_100", 0)) if "risk_score_100" in row.index else 0,
                })
        return {"expected_loss": exp, "contributors": contribs}
    # general
    total_out = float(latest["outstanding"].sum()) if "outstanding" in latest.columns else 0.0
    return {
        "n_customers":           len(latest),
        "total_outstanding":     total_out,
        "total_outstanding_fmt": _fmt_bn(total_out),
        "risk_distribution":     get_risk_distribution(latest),
        "expected_loss":         get_expected_loss_summary(latest),
        "open_alerts":           get_alert_summary(alerts).get("open_count", 0),
    }


# ─── Engine: build deterministic answer from facts ───────────────────────────

def _engine_build_answer(intent: str, facts: dict, display_year: int, role: str) -> dict:
    """
    Tạo câu trả lời deterministic từ pre-computed facts.
    Templates business-friendly: context + trend + confidence + gợi ý.
    Không cần DataFrame, không cần LLM.
    """
    logger.info("[engine_answer] intent=%s facts_keys=%s", intent, list(facts.keys()))
    # ── risk_customer ──────────────────────────────────────────────────────────
    if intent == "risk_customer":
        top = facts.get("top_customer")
        if not top:
            return {
                "answer": "Chưa đủ dữ liệu để xác định khách hàng rủi ro cao nhất. Vui lòng cập nhật mart.",
                "items": [], "has_action": False,
                "suggested_questions": _default_suggested(role),
                "source": "engine:risk",
            }
        dist  = facts.get("risk_distribution", {})
        lines = [f"Khách hàng rủi ro cao nhất: {top['customer_name']}", "", "Chỉ số chính:"]
        lines.append(f"- Điểm rủi ro: {top['risk_score']}/100")
        lines.append(f"- Dư nợ: {top['total_debt_fmt']}")
        lines.append(
            f"- Quá hạn: {top['overdue_days']} ngày"
            if top["overdue_days"] > 0 else "- Quá hạn: Chưa quá hạn"
        )
        if top.get("risk_probability", 0) > 0:
            lines.append(f"- Xác suất vỡ nợ: {top['risk_probability'] * 100:.0f}%")
        if top.get("reasons"):
            lines += ["", "Tín hiệu rủi ro:"]
            for r in top["reasons"]:
                lines.append(f"- {r}")
        action = top.get("action_suggestion", "")
        if action:
            lines += ["", f"Đề xuất hành động: {action}"]
        items = [
            {"label": "KH rủi ro cao nhất", "value": top["customer_name"]},
            {"label": "Điểm rủi ro",        "value": f"{top['risk_score']}/100"},
            {"label": "Dư nợ",              "value": top["total_debt_fmt"]},
            {"label": "KH nguy kịch (≥85)", "value": str(dist.get("critical", 0))},
            {"label": "Tổng KH rủi ro cao", "value": str(dist.get("critical", 0) + dist.get("high", 0))},
        ]
        if top["overdue_days"] > 0:
            items.insert(3, {"label": "Quá hạn", "value": f"{top['overdue_days']} ngày"})
        return {
            "answer": "\n".join(lines), "items": items[:5], "has_action": True,
            "suggested_questions": [
                "Top 5 khách hàng rủi ro cao nhất là ai?",
                "Lịch sử thanh toán của khách hàng này thế nào?",
                "Gợi ý hành động thu hồi cụ thể cho khách hàng này?",
            ],
            "source": "engine:risk",
        }

    # ── low_risk ───────────────────────────────────────────────────────────────
    if intent == "low_risk":
        low = facts.get("low_risk_customers")
        if not low or not low.get("top_low_risk"):
            return {
                "answer": "Chưa đủ dữ liệu để xác định khách hàng rủi ro thấp nhất.",
                "items": [], "has_action": False,
                "suggested_questions": _default_suggested(role),
                "source": "engine:low_risk",
            }
        rows = low["top_low_risk"]
        r1   = rows[0]
        lines = [
            f"Khách hàng rủi ro thấp nhất: {r1['customer_name']}",
            "", "Chỉ số chính:",
            f"- Điểm rủi ro: {r1['risk_score']}/100 (điểm càng thấp càng an toàn)",
            f"- Dư nợ: {r1['total_debt_fmt']}",
        ]
        if len(rows) > 1:
            lines += ["", f"Top {len(rows)} khách hàng an toàn nhất:"]
            for i, r in enumerate(rows):
                lines.append(f"- #{i+1} {r['customer_name']}: {r['risk_score']}/100  ·  {r['total_debt_fmt']}")
        return {
            "answer": "\n".join(lines),
            "items": [
                {"label": f"#{i+1} {r['customer_name']}", "value": f"Risk {r['risk_score']}/100"}
                for i, r in enumerate(rows)
            ],
            "has_action": False,
            "suggested_questions": [
                "Khách hàng nào rủi ro cao nhất hiện tại?",
                "Phân phối rủi ro toàn danh mục?",
                "Tổng dư nợ và expected loss?",
            ],
            "source": "engine:low_risk",
        }

    # ── forecast_revenue ───────────────────────────────────────────────────────
    if intent == "revenue_forecast":
        f              = facts.get("forecast", {})
        trend          = f.get("trend", {})
        payment_trend  = f.get("payment_trend", {})
        confidence     = f.get("confidence", "Trung bình")
        payment_rate   = f.get("payment_rate_pct", 0.0)
        direction      = f.get("trend_direction", "stable")
        predicted_fmt  = f.get("predicted_next_month_fmt", "N/A")
        predicted_val  = f.get("predicted_next_month", 0.0)
        basis          = f.get("prediction_basis", "")
        months_data    = f.get("months_with_data", 0)

        if predicted_val == 0.0 or months_data < 2:
            _answer_text = "Chưa đủ dữ liệu để dự báo doanh thu tháng tới."
            logger.info("[engine_answer] template=revenue_forecast insufficient_data")
            return {
                "answer": _answer_text,
                "items": [],
                "has_action": False,
                "suggested_questions": [
                    "Tổng doanh thu hiện tại là bao nhiêu?",
                    "Khách hàng nào dư nợ lớn nhất?",
                ],
                "source": "engine:forecast:no_data",
            }

        chg = trend.get("change", "")
        trend_line = ""
        if chg:
            d_word = "Tăng" if "↑" in chg else "Giảm"
            trend_line = f"{d_word} {chg.replace('↑','').replace('↓','')} so với tháng trước"

        pchg = payment_trend.get("change", "")
        payment_line = ""
        if pchg:
            p_dir = "tăng" if "↑" in pchg else "giảm"
            payment_line = f"Thu tiền {p_dir} {pchg.replace('↑','').replace('↓','')} so với tháng trước"

        lines = [
            f"📈 Dự báo doanh thu tháng tới: ~{predicted_fmt}",
            "",
        ]
        if basis:
            lines.append(f"Cơ sở dự báo: {basis}")
        if trend_line:
            lines.append(f"Xu hướng: {trend_line}")
        if payment_line:
            lines.append(payment_line)
        lines.append(f"Tỷ lệ thu tiền / doanh số: {payment_rate:.1f}%")
        lines += [
            "",
            f"Độ tin cậy: {confidence}",
            "",
            "Giới hạn dự báo:",
            f"- Dựa trên {months_data} tháng dữ liệu lịch sử — không tính biến động thị trường.",
            "- Kết quả thực tế có thể chênh lệch nếu có thay đổi đột ngột về kinh doanh.",
        ]
        if payment_rate < 70:
            lines.append(f"\n⚠ Tỷ lệ thu tiền {payment_rate:.0f}% còn thấp — đẩy mạnh thu hồi để đạt dự báo.")
        if direction == "down":
            lines.append("⚠ Doanh số đang giảm — rà soát kế hoạch kinh doanh tháng tới.")

        _answer_text = "\n".join(lines)
        logger.info(
            "[engine_answer] template=revenue_forecast confidence=%s predicted=%s answer_preview=%r",
            confidence, predicted_fmt, _answer_text[:120],
        )
        return {
            "answer": _answer_text,
            "items": [
                {"label": "Dự báo tháng tới",   "value": predicted_fmt},
                {"label": "So với tháng trước", "value": chg.replace("↑", "+").replace("↓", "") if chg else "—"},
                {"label": "Tỷ lệ thu tiền",      "value": f"{payment_rate:.1f}%"},
                {"label": "Dư nợ hiện tại",      "value": f.get("total_outstanding_fmt", "N/A")},
                {"label": "Độ tin cậy",          "value": confidence},
            ],
            "has_action": f.get("total_outstanding", 0) > 0,
            "suggested_questions": [
                "Tháng trước doanh thu thực tế là bao nhiêu?",
                "Khách hàng nào dư nợ lớn nhất?",
                "Aging quá hạn hiện tại thế nào?",
            ],
            "source": "engine:forecast",
        }

    # ── debt ───────────────────────────────────────────────────────────────────
    if intent == "debt":
        d         = facts.get("debt", {})
        aging     = d.get("aging", {})
        gt90      = aging.get("gt_90", 0)
        ov_amt    = aging.get("overdue_amount", 0.0)
        ov_pct    = d.get("overdue_pct", 0.0)
        biggest   = d.get("biggest_bucket", "")
        biggest_n = d.get("biggest_bucket_n", 0)

        lines = [
            f"Tổng dư nợ: {d.get('total_outstanding_fmt', 'N/A')}  ({d.get('n_customers', 0)} khách hàng)",
        ]
        if ov_amt > 0:
            lines.append(f"Nợ quá hạn: {_fmt_bn(ov_amt)}  ({ov_pct:.1f}% tổng dư nợ)")
        if aging:
            lines += ["", "Phân nhóm quá hạn:"]
            lines.append(f"- ≤30 ngày:   {aging.get('le_30', 0)} KH")
            lines.append(f"- 31–60 ngày: {aging.get('31_60', 0)} KH")
            lines.append(f"- 61–90 ngày: {aging.get('61_90', 0)} KH")
            lines.append(f"- >90 ngày:   {gt90} KH  ← ưu tiên thu hồi ngay")
        if gt90 > 0:
            lines += ["", f"Cảnh báo: {gt90} khách hàng quá hạn trên 90 ngày — nguy cơ khó thu hồi."]
        elif biggest and biggest_n > 0:
            lines += ["", f"Lưu ý: Nhóm {biggest} chiếm nhiều KH nhất ({biggest_n} KH)."]
        lines += ["", "Gợi ý: Xử lý nhóm >90 ngày trước, tiếp theo là 61–90 ngày."]
        return {
            "answer": "\n".join(lines),
            "items": [
                {"label": "Tổng dư nợ",    "value": d.get("total_outstanding_fmt", "N/A")},
                {"label": "Số khách hàng", "value": str(d.get("n_customers", 0))},
                {"label": "Tỷ lệ quá hạn", "value": f"{ov_pct:.1f}%"},
                {"label": ">90 ngày",      "value": f"{gt90} KH"},
                {"label": "61–90 ngày",    "value": f"{aging.get('61_90', 0)} KH"},
            ],
            "has_action": True,
            "suggested_questions": [
                "Aging quá hạn chi tiết?",
                "Khách hàng nào quá hạn trên 90 ngày?",
                "Cần thu hồi bao nhiêu trong tháng này?",
            ],
            "source": "engine:debt",
        }

    # ── alerts ─────────────────────────────────────────────────────────────────
    if intent == "alerts":
        a      = facts.get("alerts", {})
        n_open = a.get("open_count", 0)
        if n_open == 0:
            return {
                "answer": "Không có cảnh báo nào đang mở. Hệ thống hoạt động bình thường.",
                "items": [], "has_action": False,
                "suggested_questions": _default_suggested(role),
                "source": "engine:alerts",
            }
        al_list      = a.get("alerts", [])
        has_critical = a.get("has_critical", False)
        critical_note = " (có cảnh báo nguy cấp)" if has_critical else ""
        lines = [f"Tình trạng cảnh báo: {n_open} đang mở{critical_note}", "", "Cảnh báo ưu tiên:"]
        for al in al_list[:3]:
            sev = al.get("severity", "")
            sev_str = f" [{sev}]" if sev and sev.lower() not in ("", "none", "nan") else ""
            lines.append(f"- {al['title']}{sev_str}")
        lines += ["", "Hành động đề xuất: Xem xét và xử lý các cảnh báo khẩn cấp trước khi kết thúc ngày."]
        items = [
            {"label": f"Cảnh báo {i+1}", "value": al["title"]}
            for i, al in enumerate(al_list[:3])
        ]
        items.append({"label": "Tổng đang mở", "value": str(n_open)})
        return {
            "answer": "\n".join(lines), "items": items[:5], "has_action": True,
            "suggested_questions": [
                "Cảnh báo nào nguy cấp nhất?",
                "Tạo task xử lý cảnh báo?",
                "Khách hàng nào liên quan đến cảnh báo?",
            ],
            "source": "engine:alerts",
        }

    # ── tasks ──────────────────────────────────────────────────────────────────
    if intent == "tasks":
        t         = facts.get("tasks", {})
        n_pending = t.get("pending_count", 0)
        if n_pending == 0:
            return {
                "answer": "Không có việc đang chờ xử lý.",
                "items": [], "has_action": False,
                "suggested_questions": _default_suggested(role),
                "source": "engine:tasks",
            }
        task_list = t.get("tasks", [])
        lines = [f"Việc đang chờ xử lý: {n_pending} nhiệm vụ", "", "Danh sách ưu tiên:"]
        for task in task_list[:5]:
            priority = task.get("priority", "")
            state    = task.get("state", "")
            prio_str = f" [{priority}]" if priority else ""
            lines.append(f"- {task['title']}{prio_str}  ({state})")
        lines += ["", "Gợi ý: Xử lý các việc ưu tiên Cao trước, đặc biệt các KH quá hạn."]
        return {
            "answer": "\n".join(lines),
            "items": [
                {"label": task["title"][:40], "value": f"{task['priority']} | {task['state']}"}
                for task in task_list[:5]
            ],
            "has_action": True,
            "suggested_questions": [
                "Việc nào ưu tiên nhất?",
                "Cần tạo thêm task không?",
                "KH nào cần follow-up gấp?",
            ],
            "source": "engine:tasks",
        }

    # ── expected_loss ──────────────────────────────────────────────────────────
    if intent == "expected_loss":
        exp      = facts.get("expected_loss", {})
        contribs = facts.get("contributors", [])
        total_el = exp.get("expected_loss", 0.0)

        lines = [
            f"Tổng tổn thất kỳ vọng (Expected Loss): {exp.get('expected_loss_fmt', 'N/A')}",
            f"Khách hàng nguy kịch (≥85 điểm): {exp.get('critical_count', 0)}  ·  Rủi ro cao (≥70): {exp.get('high_risk_count', 0)}",
        ]
        if contribs:
            lines += ["", "Đóng góp lớn nhất:"]
            for i, c in enumerate(contribs[:3]):
                pct = c.get("pct_of_total", 0.0)
                lines.append(f"{i+1}. {c['name']}: {c['expected_loss_fmt']}  ({pct:.1f}% tổng)")
            top3_pct = sum(c.get("pct_of_total", 0.0) for c in contribs[:3])
            if top3_pct > 60:
                lines += ["", f"Rủi ro tập trung: Top 3 KH chiếm {top3_pct:.0f}% tổng expected loss — mức độ tập trung cao."]
            elif top3_pct > 40:
                lines += ["", f"Rủi ro tập trung: Top 3 KH chiếm {top3_pct:.0f}% tổng expected loss — mức trung bình."]
        lines += ["", "Gợi ý: Ưu tiên lập kế hoạch thu hồi cho các khách hàng đóng góp lớn nhất."]

        items: list[dict] = [{"label": "Expected Loss", "value": exp.get("expected_loss_fmt", "N/A")}]
        for c in contribs[:3]:
            items.append({"label": c["name"], "value": c["expected_loss_fmt"]})
        if exp.get("critical_count", 0) > 0:
            items.append({"label": "KH nguy kịch (≥85)", "value": str(exp.get("critical_count", 0))})
        return {
            "answer": "\n".join(lines), "items": items[:5], "has_action": total_el > 0,
            "suggested_questions": [
                "Khách hàng nào rủi ro cao nhất?",
                "Phân phối rủi ro toàn danh mục?",
                "Gợi ý hành động thu hồi cho top risk?",
            ],
            "source": "engine:expected_loss",
        }

    # ── general ────────────────────────────────────────────────────────────────
    dist     = facts.get("risk_distribution", {})
    exp_loss = facts.get("expected_loss", {})
    n_high   = dist.get("high", 0) + dist.get("critical", 0)
    lines    = [
        f"Tổng quan danh mục năm {display_year}:",
        f"- Tổng dư nợ: {facts.get('total_outstanding_fmt', 'N/A')}  ({facts.get('n_customers', 0)} khách hàng)",
        f"- KH rủi ro cao (≥70 điểm): {n_high}",
        f"- KH nguy kịch (≥85 điểm): {dist.get('critical', 0)}",
        f"- Expected loss: {exp_loss.get('expected_loss_fmt', 'N/A')}",
    ]
    if facts.get("open_alerts", 0) > 0:
        lines.append(f"- Cảnh báo đang mở: {facts['open_alerts']}")
    return {
        "answer": "\n".join(lines),
        "items": [
            {"label": "Tổng dư nợ chưa thu",  "value": facts.get("total_outstanding_fmt", "N/A")},
            {"label": "Số khách hàng",         "value": str(facts.get("n_customers", 0))},
            {"label": "KH rủi ro cao (≥70)",   "value": str(n_high)},
            {"label": "KH nguy kịch (≥85)",    "value": str(dist.get("critical", 0))},
            {"label": "Expected loss",          "value": exp_loss.get("expected_loss_fmt", "N/A")},
        ],
        "has_action": n_high > 0,
        "suggested_questions": _default_suggested(role),
        "source": "engine:general",
    }


# ─── LLM context builder from pre-computed facts ─────────────────────────────

def _build_facts_context_for_llm(intent: str, facts: dict, display_year: int) -> str:
    """
    Build compact context string từ pre-computed facts để inject vào LLM.
    LLM CHỈ được diễn giải — không tự tính lại từ số liệu mới.
    """
    if intent == "risk_customer":
        top = facts.get("top_customer")
        if top:
            return build_risk_explanation_context(top, display_year)
        return f"[Năm {display_year}] Không đủ dữ liệu risk score."

    if intent == "low_risk":
        low = facts.get("low_risk_customers")
        if not low or not low.get("top_low_risk"):
            return f"[Năm {display_year}] Không đủ dữ liệu."
        rows = low["top_low_risk"]
        lines = [f"[FACTS — KH rủi ro thấp nhất, năm {display_year}]"]
        for i, r in enumerate(rows[:5]):
            lines.append(f"  {i+1}. {r['customer_name']}: {r['risk_score']}/100 | Nợ:{r['total_debt_fmt']}")
        lines.append("\nYÊU CẦU: Giải thích ngắn gọn tại sao các KH này có rủi ro thấp.")
        return "\n".join(lines)

    if intent == "revenue_forecast":
        f = facts.get("forecast", {})
        trend = f.get("trend", {})
        return (
            f"[Doanh thu {display_year}] DS: {f.get('total_sales_fmt', 'N/A')} | "
            f"Thu: {f.get('total_payment_fmt', 'N/A')} | Nợ: {f.get('total_outstanding_fmt', 'N/A')} | "
            f"Xu hướng: {trend.get('change', 'N/A')}"
        )

    if intent == "debt":
        d     = facts.get("debt", {})
        aging = d.get("aging", {})
        return (
            f"[Công nợ {display_year}] Tổng: {d.get('total_outstanding_fmt', 'N/A')} | "
            f"KH: {d.get('n_customers', 0)} | "
            f"≤30d:{aging.get('le_30',0)} 31-60d:{aging.get('31_60',0)} "
            f"61-90d:{aging.get('61_90',0)} >90d:{aging.get('gt_90',0)}"
        )

    if intent == "alerts":
        a  = facts.get("alerts", {})
        al = "\n".join(f"  - {al['title']}" for al in a.get("alerts", []))
        return f"[Cảnh báo] Đang mở: {a.get('open_count', 0)}\n{al}"

    if intent == "tasks":
        t  = facts.get("tasks", {})
        tl = "\n".join(f"  - {task['title']} [{task['priority']}]" for task in t.get("tasks", []))
        return f"[Tasks] Đang chờ: {t.get('pending_count', 0)}\n{tl}"

    # general
    dist     = facts.get("risk_distribution", {})
    exp_loss = facts.get("expected_loss", {})
    return (
        f"[Tóm tắt {display_year}] "
        f"Nợ: {facts.get('total_outstanding_fmt', 'N/A')} | KH: {facts.get('n_customers', 0)} | "
        f"Nguy kịch: {dist.get('critical', 0)} | Expected loss: {exp_loss.get('expected_loss_fmt', 'N/A')}"
    )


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

    Architecture: Deterministic engine first, optional LLM explanation second.

    Flow:
      1. detect_intent()
      2. _engine_compute_facts()       → structured facts (source of truth)
      3. _engine_build_answer()        → deterministic answer (always available)
      4. _is_analytical_question()     → decide if LLM needed
      5. (optional) LLM backend        → explanation/analysis only
      6. Merge: engine items + LLM answer (or engine answer)

    Returns:
        {intent, facts, answer, items, has_action, suggested_questions,
         source ("engine" | "engine+llm"), llm_used (bool)}
    """
    import time
    t0 = time.time()

    n_co    = len(companies) if companies else 1
    q_lower = question.lower()

    # ── 1. Intent detection ──────────────────────────────────────────────────
    intent = "low_risk" if _is_low_risk_intent(q_lower) else detect_intent(question)

    logger.info(
        "[copilot] mode=%s role=%s companies=%d intent=%s question=%r",
        COPILOT_MODE, role, n_co, intent, question[:80],
    )
    print(
        f"[copilot_start] intent={intent} mode={COPILOT_MODE} role={role} q={question[:80]!r}",
        flush=True,
    )

    # ── 2. Engine: compute structured facts (always, source of truth) ────────
    facts = _engine_compute_facts(intent, df, latest, alerts, tasks, display_year)

    # ── 3. Engine: build deterministic answer ────────────────────────────────
    det = _engine_build_answer(intent, facts, display_year, role)
    det.update({"facts": facts, "llm_used": False, "intent": intent})

    # ── 4. Decide if LLM needed ──────────────────────────────────────────────
    # LLM chỉ gọi khi: câu phân tích/giải thích + intent "general" + mode khả dụng
    needs_llm = (
        (_is_analytical_question(question) or intent == "general")
        and COPILOT_MODE in ("ollama", "openai", "claude", "local")
    )

    if not needs_llm:
        elapsed_ms = round((time.time() - t0) * 1000)
        logger.info(
            "[copilot] intent=%s selected_engine=%s llm_used=False total_duration_ms=%d",
            intent, det.get("source", "engine"), elapsed_ms,
        )
        print(
            f"[copilot_done] intent={intent} engine={det.get('source')} "
            f"llm_used=False duration_ms={elapsed_ms}",
            flush=True,
        )
        if not det.get("suggested_questions"):
            det["suggested_questions"] = _default_suggested(role)
        return det

    # ── 5. LLM: explain/analyze using pre-computed facts as context ──────────
    ctx          = _build_facts_context_for_llm(intent, facts, display_year)
    sys_override = _EXPLANATION_SYSTEM_PROMPT if intent == "risk_customer" else None

    llm_ok = False
    llm_r: dict = {}
    try:
        if COPILOT_MODE == "ollama":
            llm_r = _ask_ollama(question, ctx, role, intent=intent)
        elif COPILOT_MODE == "openai":
            llm_r = _ask_openai(question, ctx, role, system_prompt_override=sys_override)
        elif COPILOT_MODE == "claude":
            llm_r = _ask_claude(question, ctx, role, system_prompt_override=sys_override)
        elif COPILOT_MODE == "local":
            llm_r = _ask_local(question, ctx, role)
        else:
            raise ValueError(f"COPILOT_MODE không hợp lệ: '{COPILOT_MODE}'")
        llm_ok = True
    except Exception as exc:
        logger.error("[copilot] LLM failed (%s: %s) → engine fallback", type(exc).__name__, exc)

    elapsed_ms = round((time.time() - t0) * 1000)

    # ── 6. Merge: engine facts/items + LLM answer (if available) ────────────
    if llm_ok:
        # Engine is source of truth for structured data — LLM only contributes the answer text
        llm_r["facts"]      = facts
        llm_r["items"]      = det["items"]        # always engine items, never LLM-chosen
        llm_r["has_action"] = det.get("has_action", llm_r.get("has_action", False))
        llm_r["llm_used"]   = True
        llm_r["intent"]     = intent
        llm_r["source"]     = "engine+llm"
        if not llm_r.get("suggested_questions"):
            llm_r["suggested_questions"] = _default_suggested(role)
        logger.info(
            "[copilot] intent=%s selected_engine=engine+llm llm_used=True total_duration_ms=%d answer_len=%d",
            intent, elapsed_ms, len(llm_r.get("answer", "")),
        )
        print(
            f"[copilot_done] intent={intent} engine=engine+llm llm_used=True duration_ms={elapsed_ms}",
            flush=True,
        )
        return llm_r
    else:
        det["answer"] = "Dựa trên dữ liệu hệ thống. " + det.get("answer", "")
        if not det.get("suggested_questions"):
            det["suggested_questions"] = _default_suggested(role)
        logger.info(
            "[copilot] intent=%s selected_engine=%s llm_used=False(LLM_fail) total_duration_ms=%d",
            intent, det.get("source", "engine"), elapsed_ms,
        )
        print(
            f"[copilot_done] intent={intent} engine={det.get('source')} "
            f"llm_used=False(fail) duration_ms={elapsed_ms}",
            flush=True,
        )
        return det

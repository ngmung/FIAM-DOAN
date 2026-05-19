"""
scripts/preview_copilot_context.py

Preview context thực tế gửi vào LLM — không cần Ollama chạy.
Dùng để debug prompt engineering và verify data pipeline.

Usage:
  python scripts/preview_copilot_context.py
  python scripts/preview_copilot_context.py --company CNGTYT050221 --role admin
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

from dotenv import load_dotenv
load_dotenv(ROOT / ".env")

import pandas as pd
from app.services.copilot_llm_service import (
    build_financial_context,
    _compact_context,
    SYSTEM_PROMPT,
    _JSON_COMPACT,
    OLLAMA_MODEL,
)

# ── Helpers ───────────────────────────────────────────────────────────────────

MART_CANDIDATES = [
    "risk_dashboard_table.csv",
    "risk_dashboard_table_v2.csv",
]

def find_mart(company_id: str) -> Path | None:
    bases = [
        ROOT / "data" / "companies" / company_id / "marts",
        ROOT / "data" / "marts",
    ]
    for base in bases:
        for name in MART_CANDIDATES:
            p = base / name
            if p.exists():
                return p
    return None


def load_mart(company_id: str) -> pd.DataFrame:
    p = find_mart(company_id)
    if p is None:
        raise FileNotFoundError(f"Không tìm thấy mart cho company_id={company_id!r}")
    print(f"[info] Đọc mart: {p}")
    df = pd.read_csv(p, low_memory=False)
    df.columns = df.columns.str.strip().str.lower()
    return df


def get_latest(df: pd.DataFrame) -> pd.DataFrame:
    if "month" in df.columns:
        df["month"] = df["month"].astype(str)
        idx = df.groupby("customer_id")["month"].idxmax()
        latest = df.loc[idx].copy()
    else:
        latest = df.copy()

    # Tính outstanding nếu chưa có
    if "outstanding" not in latest.columns:
        if "total_sales" in latest.columns and "total_payment" in latest.columns:
            latest["outstanding"] = (
                latest["total_sales"].fillna(0) - latest["total_payment"].fillna(0)
            ).clip(lower=0)
        else:
            latest["outstanding"] = 0.0

    return latest.reset_index(drop=True)


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Preview FIAM AI Copilot context pipeline")
    parser.add_argument("--company", default="company_1_phuong_bac")
    parser.add_argument("--role", default="admin", choices=["admin", "accountant"])
    parser.add_argument("--question", default="Khách hàng nào rủi ro cao nhất và tôi nên làm gì?")
    parser.add_argument("--max-chars", type=int, default=1500)
    args = parser.parse_args()

    print("=" * 70)
    print(f"  FIAM AI Copilot — Context Pipeline Preview")
    print(f"  Company: {args.company}  |  Role: {args.role}  |  Model: {OLLAMA_MODEL}")
    print("=" * 70)

    # 1. Load dữ liệu
    try:
        df = load_mart(args.company)
        latest = get_latest(df)
    except FileNotFoundError as e:
        print(f"[ERROR] {e}")
        # Tạo dữ liệu giả để demo
        print("[demo] Tạo dữ liệu mẫu để preview...")
        import numpy as np
        rng = np.random.default_rng(42)
        n = 20
        months = ["2024-10", "2024-11", "2024-12"]
        records = []
        for i in range(n):
            for m in months:
                records.append({
                    "customer_id":     f"KH{i+1:03d}",
                    "customer_name":   f"Công ty {chr(65+i)} Co.",
                    "month":           m,
                    "total_sales":     rng.uniform(500e6, 5e9),
                    "total_payment":   rng.uniform(200e6, 4.5e9),
                    "risk_score_100":  rng.uniform(10, 95),
                    "risk_probability": rng.uniform(0.05, 0.90),
                    "collection_gap":  rng.choice([0, 0, 0, 15, 30, 45, 75, 120], p=[0.4,0.15,0.1,0.1,0.1,0.05,0.05,0.05]),
                    "action_suggestion": rng.choice([
                        "Liên hệ nhắc nợ qua điện thoại",
                        "Gửi thư nhắc thanh toán chính thức",
                        "Đề nghị cơ cấu nợ",
                        "Dừng bán chịu, yêu cầu thanh toán ngay",
                        None,
                    ]),
                })
        df = pd.DataFrame(records)
        latest = get_latest(df)

    year = int(str(df["month"].max())[:4]) if "month" in df.columns else 2024
    print(f"[info] Rows: {len(df):,} | Customers: {latest['customer_id'].nunique()} | Year: {year}")
    print(f"[info] Columns: {list(df.columns)}")
    print()

    # 2. Build full context
    sample_alerts = [
        {"title": "SLA breach", "message": "KH Công ty A Co. chưa thanh toán 90 ngày", "status": "open"},
        {"title": "High risk alert", "message": "3 KH mới vượt ngưỡng nguy kịch (≥85)", "status": "open"},
    ]
    sample_tasks = [
        {"title": "Gọi điện nhắc KH003", "priority": "Cao", "state": "todo"},
        {"title": "Chuẩn bị báo cáo tuần", "priority": "TB", "state": "in_progress"},
    ]

    full_context = build_financial_context(
        df=df,
        latest=latest,
        role=args.role,
        display_year=year,
        alerts=sample_alerts,
        tasks=sample_tasks,
        companies=[{"company_id": args.company}],
    )

    compact = _compact_context(full_context, args.max_chars)

    # 3. In kết quả
    print("─" * 70)
    print("  FULL CONTEXT (gửi vào build_financial_context)")
    print("─" * 70)
    print(full_context)
    print()

    print("─" * 70)
    print(f"  COMPACT CONTEXT (max {args.max_chars} chars → gửi vào Ollama)")
    print("─" * 70)
    print(compact)
    print()

    print("─" * 70)
    print("  SYSTEM PROMPT")
    print("─" * 70)
    print(SYSTEM_PROMPT)
    print()

    print("─" * 70)
    print("  FULL PROMPT GỬI VÀO MODEL")
    print("─" * 70)
    role_label = "quản lý" if args.role == "admin" else "kế toán"
    full_prompt = (
        f"[SYSTEM]\n{SYSTEM_PROMPT}\n\n"
        f"[USER]\n{compact}\n\n"
        f"Câu hỏi của {role_label}: {args.question}\n\n"
        f"{_JSON_COMPACT}"
    )
    print(full_prompt)
    print()

    print("─" * 70)
    print("  THỐNG KÊ TOKEN ƯỚC TÍNH")
    print("─" * 70)
    sys_tokens    = len(SYSTEM_PROMPT) // 4
    ctx_tokens    = len(compact) // 4
    q_tokens      = len(args.question) // 4
    inst_tokens   = len(_JSON_COMPACT) // 4
    total_tokens  = sys_tokens + ctx_tokens + q_tokens + inst_tokens
    print(f"  System prompt  : ~{sys_tokens} tokens")
    print(f"  Context compact: ~{ctx_tokens} tokens")
    print(f"  Question       : ~{q_tokens} tokens")
    print(f"  JSON instruction: ~{inst_tokens} tokens")
    print(f"  TOTAL INPUT    : ~{total_tokens} tokens  (model limit: ~4096)")
    print(f"  Full context len: {len(full_context)} chars")
    print(f"  Compact len    : {len(compact)} chars")
    print()

    if total_tokens > 3500:
        print("  ⚠ WARNING: prompt dài, có thể vượt context window của model 3B")
        print("     → Giảm max_chars hoặc cắt bớt sections")
    else:
        print(f"  ✓ Prompt fit trong context window (còn ~{4096 - total_tokens} tokens cho output)")


if __name__ == "__main__":
    main()

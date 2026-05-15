"""
scripts/test_copilot.py
Test AI Copilot LLM service — hỗ trợ multi-company admin.

Cách dùng:
  # Local (cần .env trong thư mục gốc):
  cd DOAN
  python scripts/test_copilot.py

  # Trong Docker container:
  docker exec -it fiam_api python scripts/test_copilot.py

Yêu cầu:
  - File .env đã có OPENAI_API_KEY hoặc ANTHROPIC_API_KEY
  - pip install openai anthropic pandas  (đã có trong requirements.txt)
"""

import os
import sys
from pathlib import Path

# ─── setup path ──────────────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

# Load .env nếu chạy local
try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    print("[setup] .env loaded from:", ROOT / ".env")
except ImportError:
    pass

# ─── import service ──────────────────────────────────────────────────────────
try:
    from services.copilot_llm_service import (
        ask_copilot_llm,
        build_context,
        COPILOT_MODE,
        OPENAI_API_KEY,
        ANTHROPIC_API_KEY,
        CLAUDE_MODEL,
        OPENAI_MODEL,
    )
except ImportError as e:
    print(f"[ERROR] Không import được service: {e}")
    print("  Kiểm tra: pip install openai anthropic pandas")
    sys.exit(1)

import pandas as pd

# ─── print config ─────────────────────────────────────────────────────────────
print("\n" + "=" * 65)
print("FIAM AI Copilot — Multi-Company Test Script")
print("=" * 65)
print(f"COPILOT_MODE     : {COPILOT_MODE}")
if COPILOT_MODE == "openai":
    key_preview = OPENAI_API_KEY[:8] + "..." if OPENAI_API_KEY else "(chưa cấu hình)"
    print(f"OPENAI_API_KEY   : {key_preview}")
    print(f"OPENAI_MODEL     : {OPENAI_MODEL}")
elif COPILOT_MODE == "claude":
    key_preview = ANTHROPIC_API_KEY[:12] + "..." if ANTHROPIC_API_KEY else "(chưa cấu hình)"
    print(f"ANTHROPIC_API_KEY: {key_preview}")
    print(f"CLAUDE_MODEL     : {CLAUDE_MODEL}")
else:
    print("LOCAL MODEL MODE")
print("=" * 65)

# ─── Scenario 1: Single-company admin (như trước) ────────────────────────────
print("\n[SCENARIO 1] Admin 1 công ty (Phương Bắc — PB2025)")
print("-" * 65)

df_single = pd.DataFrame({
    "customer_id":    ["KH001",        "KH002",        "KH003"],
    "customer_name":  ["Cty Alpha",    "Cty Beta",     "Cty Gamma"],
    "total_sales":    [2_000_000_000,  1_500_000_000,  800_000_000],
    "total_payment":  [1_200_000_000,  400_000_000,    750_000_000],
    "collection_gap": [45,             90,             0],
    "month":          ["2025-12",      "2025-12",      "2025-12"],
    "_company_id":    ["PB2025",       "PB2025",       "PB2025"],
})
latest_single = df_single.copy()
latest_single["outstanding"]    = latest_single["total_sales"] - latest_single["total_payment"]
latest_single["risk_score_100"] = [72, 88, 30]

companies_single = [{"company_id": "PB2025"}]

ctx_single = build_context(
    df_single, latest_single, "admin", 2025,
    companies=companies_single,
)
print("[Context preview — 1 công ty]")
for line in ctx_single.split("\n")[:6]:
    print(" ", line)
print("  ...")

result_s1 = ask_copilot_llm(
    question="Tổng quan công nợ công ty năm 2025?",
    df=df_single,
    latest=latest_single,
    role="admin",
    display_year=2025,
    companies=companies_single,
)
print(f"\n  Source  : {result_s1.get('source', '?')}")
print(f"  Answer  : {result_s1['answer'][:250]}{'...' if len(result_s1['answer']) > 250 else ''}")
print(f"  Items   : {result_s1['items']}")

# ─── Scenario 2: Multi-company admin (2 công ty) ─────────────────────────────
print("\n\n[SCENARIO 2] Admin quản lý 2 công ty (PB2025 + SP2025)")
print("-" * 65)

# Công ty 1: Phương Bắc (PB2025)
df_pb = pd.DataFrame({
    "customer_id":    ["KH001",        "KH002",        "KH003"],
    "customer_name":  ["Cty Alpha",    "Cty Beta",     "Cty Gamma"],
    "total_sales":    [2_000_000_000,  1_500_000_000,  800_000_000],
    "total_payment":  [1_200_000_000,  400_000_000,    750_000_000],
    "collection_gap": [45,             90,             0],
    "month":          ["2025-12",      "2025-12",      "2025-12"],
    "_company_id":    ["PB2025",       "PB2025",       "PB2025"],
})

# Công ty 2: Sao Phương (SP2025)
df_sp = pd.DataFrame({
    "customer_id":    ["KH101",        "KH102",        "KH103",        "KH104"],
    "customer_name":  ["Cty Delta",    "Cty Epsilon",  "Cty Zeta",     "Cty Eta"],
    "total_sales":    [3_500_000_000,  900_000_000,    1_200_000_000,  450_000_000],
    "total_payment":  [2_000_000_000,  100_000_000,    1_150_000_000,  400_000_000],
    "collection_gap": [60,             120,            5,              0],
    "month":          ["2025-12",      "2025-12",      "2025-12",      "2025-12"],
    "_company_id":    ["SP2025",       "SP2025",       "SP2025",       "SP2025"],
})

# Merge 2 công ty
df_multi = pd.concat([df_pb, df_sp], ignore_index=True)
latest_multi = df_multi.copy()
latest_multi["outstanding"] = (
    latest_multi["total_sales"] - latest_multi["total_payment"]
).clip(lower=0)
latest_multi["risk_score_100"] = [72, 88, 30, 65, 95, 20, 40]

companies_multi = [
    {"company_id": "PB2025"},
    {"company_id": "SP2025"},
]

ctx_multi = build_context(
    df_multi, latest_multi, "admin", 2025,
    companies=companies_multi,
)
print("[Context preview — 2 công ty]")
for line in ctx_multi.split("\n")[:8]:
    print(" ", line)
print("  ...")

QUESTIONS_MULTI = [
    "Tổng quan công nợ của tất cả công ty tôi quản lý năm 2025?",
    "Khách hàng nào rủi ro cao nhất trên toàn bộ danh mục? Tôi nên làm gì?",
    "So sánh hiệu quả thu hồi giữa các công ty tôi quản lý?",
]

print(f"\n[2/3] Gọi ask_copilot_llm với {len(QUESTIONS_MULTI)} câu hỏi...\n")

last_result = None
for i, question in enumerate(QUESTIONS_MULTI, 1):
    print(f"  Câu {i}: {question!r}")
    result = ask_copilot_llm(
        question=question,
        df=df_multi,
        latest=latest_multi,
        role="admin",
        display_year=2025,
        companies=companies_multi,
    )
    last_result = result
    print(f"  Source  : {result.get('source', '?')}")
    print(f"  Answer  : {result['answer'][:280]}{'...' if len(result['answer']) > 280 else ''}")
    if result['items']:
        print(f"  Items   : {result['items'][:3]}")
    print(f"  Action  : {result['has_action']}")
    if result.get('suggested_questions'):
        print(f"  Suggest : {result['suggested_questions'][:2]}")
    print()

# ─── Scenario 3: Accountant (1 công ty, quyền hạn chế) ──────────────────────
print("\n[SCENARIO 3] Accountant — 1 công ty (SP2025)")
print("-" * 65)

latest_sp = df_sp.copy()
latest_sp["outstanding"] = (latest_sp["total_sales"] - latest_sp["total_payment"]).clip(lower=0)
latest_sp["risk_score_100"] = [65, 95, 20, 40]

result_acc = ask_copilot_llm(
    question="Hôm nay tôi nên gọi cho khách hàng nào trước?",
    df=df_sp,
    latest=latest_sp,
    role="accountant",
    display_year=2025,
    companies=[{"company_id": "SP2025"}],
)
print(f"  Source  : {result_acc.get('source', '?')}")
print(f"  Answer  : {result_acc['answer'][:280]}{'...' if len(result_acc['answer']) > 280 else ''}")

# ─── summary ─────────────────────────────────────────────────────────────────
print("\n" + "=" * 65)
source = (last_result or result_acc).get("source", "")
if source.startswith("fallback"):
    print("⚠  Kết quả từ FALLBACK — LLM chưa hoạt động.")
    print("   Kiểm tra API key và COPILOT_MODE trong .env")
elif source.startswith("error"):
    print("✗  LLM báo lỗi. Xem chi tiết ở trên.")
else:
    print("✓  LLM phản hồi thành công (multi-company)!")
print("=" * 65)

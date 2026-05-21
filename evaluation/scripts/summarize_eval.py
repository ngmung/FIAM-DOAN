import csv
import json
from pathlib import Path
from collections import defaultdict

CSV_PATH = Path("evaluation/results/manual_eval_sheet_v1.csv")
JSON_PATH = Path("evaluation/results/eval_summary_v1.json")

stats = defaultdict(lambda: {
    "n": 0,
    "base": 0.0,
    "lora": 0.0,
    "lora_win": 0,
    "base_win": 0,
    "tie": 0,
})

with CSV_PATH.open("r", encoding="utf-8-sig", newline="") as f:
    reader = csv.DictReader(f)

    for row in reader:
        if not row["base_score_1_5"] or not row["lora_score_1_5"]:
            continue

        cat = row["category"]
        base = float(row["base_score_1_5"])
        lora = float(row["lora_score_1_5"])

        stats[cat]["n"] += 1
        stats[cat]["base"] += base
        stats[cat]["lora"] += lora

        if lora > base:
            stats[cat]["lora_win"] += 1
        elif base > lora:
            stats[cat]["base_win"] += 1
        else:
            stats[cat]["tie"] += 1

# ── console output (unchanged) ────────────────────────────────────────────────
print("=== FIAM LoRA Evaluation Summary ===")

if not stats:
    print("No scored rows yet. Fill base_score_1_5 and lora_score_1_5 first.")

for cat, s in stats.items():
    n = s["n"]

    if n == 0:
        continue

    print()
    print(cat)
    print("  n:", n)
    print("  base avg:", round(s["base"] / n, 2))
    print("  lora avg:", round(s["lora"] / n, 2))
    print("  lora wins:", s["lora_win"])
    print("  base wins:", s["base_win"])
    print("  ties:", s["tie"])

# ── JSON output ───────────────────────────────────────────────────────────────
if not stats:
    summary = {"total_scored": 0, "message": "No scored rows yet"}
else:
    total = sum(s["n"] for s in stats.values())
    total_base = sum(s["base"] for s in stats.values())
    total_lora = sum(s["lora"] for s in stats.values())
    lora_wins = sum(s["lora_win"] for s in stats.values())
    base_wins = sum(s["base_win"] for s in stats.values())
    ties = sum(s["tie"] for s in stats.values())

    breakdown = {}
    for cat, s in stats.items():
        n = s["n"]
        breakdown[cat] = {
            "n": n,
            "base_avg": round(s["base"] / n, 4),
            "lora_avg": round(s["lora"] / n, 4),
            "lora_wins": s["lora_win"],
            "base_wins": s["base_win"],
            "ties": s["tie"],
        }

    summary = {
        "total_scored": total,
        "base_avg": round(total_base / total, 4),
        "lora_avg": round(total_lora / total, 4),
        "lora_wins": lora_wins,
        "base_wins": base_wins,
        "ties": ties,
        "lora_win_rate": round(lora_wins / total, 4),
        "base_win_rate": round(base_wins / total, 4),
        "tie_rate": round(ties / total, 4),
        "breakdown": breakdown,
    }

JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
JSON_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"\nJSON written -> {JSON_PATH}")

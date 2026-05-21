import csv
from pathlib import Path
from collections import defaultdict

p = Path("evaluation/results/manual_eval_sheet_v1.csv")

stats = defaultdict(lambda: {
    "n": 0,
    "base": 0.0,
    "lora": 0.0,
    "lora_win": 0,
    "base_win": 0,
    "tie": 0,
})

with p.open("r", encoding="utf-8-sig", newline="") as f:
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
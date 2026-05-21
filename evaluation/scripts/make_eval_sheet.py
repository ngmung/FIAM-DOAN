import json
import csv
from pathlib import Path

src = Path("evaluation/benchmark_questions_v1.jsonl")
dst = Path("evaluation/results/manual_eval_sheet_v1.csv")

rows = []

for line in src.read_text(encoding="utf-8").splitlines():
    line = line.strip()

    if not line:
        continue
    

    item = json.loads(line)

    rows.append({
        "id": item["id"],
        "category": item["category"],
        "question": item["question"],
        "context": item.get("context", ""),
        "expected_rules": " | ".join(item.get("expected_rules", [])),
        "base_answer": "",
        "lora_answer": "",
        "base_score_1_5": "",
        "lora_score_1_5": "",
        "winner": "",
        "notes": "",
    })

dst.parent.mkdir(parents=True, exist_ok=True)

with dst.open("w", encoding="utf-8-sig", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)

print("Created:", dst)
print("Rows:", len(rows))
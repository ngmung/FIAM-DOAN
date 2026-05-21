import json
from pathlib import Path

src = Path("data/finetune/fiam_qwen_lora_v1.jsonl")
dst = Path("training/outputs/fiam_qwen_lora_chat.jsonl")

dst.parent.mkdir(parents=True, exist_ok=True)

SYSTEM_PROMPT = (
    "Bạn là FIAM Copilot, trợ lý AI tài chính doanh nghiệp. "
    "Trả lời bằng tiếng Việt, rõ ràng, đúng nghiệp vụ. "
    "Không bịa số liệu. "
    "Không tự tạo số liệu nếu dữ liệu không cung cấp. "
    "Phân biệt rõ rủi ro thu hồi hiện tại và cảnh báo hành vi tương lai. "
    "Không kết luận rủi ro thu hồi cao nếu outstanding = 0đ."
)

count = 0

with src.open("r", encoding="utf-8") as f_in, dst.open("w", encoding="utf-8") as f_out:

    for line_no, line in enumerate(f_in, 1):

        line = line.strip()

        if not line:
            continue

        row = json.loads(line)

        instruction = row["instruction"].strip()
        inp = row.get("input", "").strip()
        output = row["output"].strip()

        user_content = instruction

        if inp:
            user_content += "\n\nDữ liệu ngữ cảnh:\n" + inp

        chat = {
            "messages": [
                {
                    "role": "system",
                    "content": SYSTEM_PROMPT
                },
                {
                    "role": "user",
                    "content": user_content
                },
                {
                    "role": "assistant",
                    "content": output
                }
            ]
        }

        f_out.write(
            json.dumps(chat, ensure_ascii=False) + "\n"
        )

        count += 1

print("Saved:", dst)
print("Rows:", count)
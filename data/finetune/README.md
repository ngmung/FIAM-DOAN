# FIAM Qwen LoRA Fine-tuning Dataset v1

## Mục đích

Dataset này được tạo để fine-tune **Qwen 2.5 3B** sử dụng phương pháp **LoRA** (Low-Rank Adaptation), nhằm huấn luyện mô hình trả lời các câu hỏi nghiệp vụ của **FIAM Copilot** bằng tiếng Việt theo phong cách kinh doanh chuyên nghiệp.

Mô hình sau khi fine-tune sẽ hiểu đúng các khái niệm nghiệp vụ của hệ thống FIAM (Financial & Accounts Management) và trả lời theo đúng ngữ nghĩa nội bộ, tránh hallucination số liệu.

---

## Format

File: `fiam_qwen_lora_v1.jsonl`

Mỗi dòng là một JSON object theo chuẩn Alpaca instruction format:

```json
{
  "instruction": "Câu hỏi hoặc yêu cầu của người dùng",
  "input": "Dữ liệu ngữ cảnh cung cấp cho mô hình (có thể rỗng)",
  "output": "Câu trả lời mẫu đúng chuẩn FIAM"
}
```

- `instruction`: câu hỏi hoặc lệnh từ người dùng
- `input`: dữ liệu ngữ cảnh (số liệu, tên khách hàng, trạng thái hệ thống). Để rỗng `""` nếu không cần
- `output`: câu trả lời mẫu — có tiêu đề, bullet points, bảng markdown nếu phù hợp

---

## Phân bố danh mục (150 examples)

| # | Danh mục | Số lượng | Mô tả |
|---|---|---|---|
| 1 | Risk customer / collection risk | 15 | Đánh giá điểm rủi ro thu hồi, ưu tiên thu hồi, giải thích ngưỡng |
| 2 | Behavioral early warning 30d | 15 | Cảnh báo hành vi sớm, tín hiệu thay đổi, hành động phòng ngừa |
| 3 | Risk debt amount | 15 | Phân tích công nợ có rủi ro, tuổi nợ, tỷ lệ thu hồi |
| 4 | Revenue forecast | 15 | Dự báo doanh thu, độ chính xác, điều chỉnh theo rủi ro |
| 5 | Industry risk | 14 | Rủi ro theo ngành, hệ số ngành, đặc thù thanh toán |
| 6 | Workflow help | 15 | Hướng dẫn sử dụng hệ thống, xuất báo cáo, cài đặt cảnh báo |
| 7 | Follow-up recommendation | 15 | Khuyến nghị bước tiếp theo trong quy trình thu hồi |
| 8 | Explainability | 15 | Giải thích lý do điểm thay đổi, giới hạn mô hình |
| 9 | Ambiguous follow-up | 16 | Câu hỏi mơ hồ, hội thoại đa lượt, làm rõ ngữ cảnh |
| 10 | Data quality / insufficient data | 16 | Cảnh báo dữ liệu kém, thiếu dữ liệu, mâu thuẫn số liệu |

---

## Cách thêm examples mới

### Bước 1: Chọn danh mục
Xác định example mới thuộc danh mục nào trong 10 danh mục trên.

### Bước 2: Viết theo format
```json
{
  "instruction": "Câu hỏi ngắn gọn, rõ ràng",
  "input": "Dữ liệu ngữ cảnh nếu cần (dùng placeholder như 'Công ty A', 'Công ty B')",
  "output": "Câu trả lời có cấu trúc: tiêu đề ## và ###, bullet points, bảng nếu cần"
}
```

### Bước 3: Append vào file
```python
import json

new_example = {
    "instruction": "...",
    "input": "...",
    "output": "..."
}

with open('data/finetune/fiam_qwen_lora_v1.jsonl', 'a', encoding='utf-8') as f:
    f.write(json.dumps(new_example, ensure_ascii=False) + '\n')
```

### Bước 4: Validate
```python
with open('data/finetune/fiam_qwen_lora_v1.jsonl', encoding='utf-8') as f:
    for i, line in enumerate(f, 1):
        obj = json.loads(line)  # sẽ raise nếu JSON lỗi
        assert 'instruction' in obj and 'input' in obj and 'output' in obj, f'Line {i} thiếu field'
print('OK')
```

---

## Quy tắc viết example an toàn

### Tên khách hàng
- **LUÔN** dùng placeholder: `Công ty A`, `Công ty B`, `Công ty X`, `Công ty Y`...
- **KHÔNG** dùng tên công ty thực ngoài đời (VinGroup, FPT, v.v.)

### Số liệu trong output
- **KHÔNG** hallucinate số liệu mới nếu không có trong `input`
- Nếu cần số ví dụ minh họa → ghi rõ "ví dụ" hoặc "giả sử"
- Số liệu trong output phải **xuất phát từ input** hoặc là **tính toán rõ ràng từ input**

### Ngữ nghĩa FIAM — bắt buộc tuân thủ

| Quy tắc | Đúng | Sai |
|---|---|---|
| Hai chỉ số độc lập | `collection_risk_score ≠ behavioral_warning_score` | Dùng hai chỉ số này thay thế nhau |
| Nợ 0đ không thể điểm cao nhất | "0đ công nợ → điểm không thể 88" | Bỏ qua mâu thuẫn này |
| Nợ rủi ro ≠ tổng AR | Phân tách rõ ràng | Nói "toàn bộ AR là nợ rủi ro" |
| Xác suất chưa hiệu chỉnh | Dùng "mức cảnh báo nội bộ" hoặc "ước tính" | Đưa ra xác suất tuyệt đối như sự thật |

### Giọng văn
- Tiếng Việt kinh doanh chuyên nghiệp
- Không dùng tên feature kỹ thuật thô (`collection_risk_score`, `behavioral_warning_flag`)
- Output có cấu trúc: tiêu đề `##`, bullet `-`, bảng `|---|` khi có nhiều chỉ số
- Câu trả lời ngắn gọn, đủ thông tin — không lan man

### Không hallucinate
- Nếu không có đủ dữ liệu → nói rõ "không đủ dữ liệu để đánh giá"
- Nếu không chắc → dùng "có thể", "ước tính", "thường gặp"

---

## Sử dụng cho training

Framework được khuyến nghị: **LLaMA Factory** hoặc **Unsloth** với Qwen 2.5 3B.

```bash
# Ví dụ với LLaMA Factory
python src/train_bash.py \
    --stage sft \
    --model_name_or_path Qwen/Qwen2.5-3B-Instruct \
    --dataset fiam_qwen_lora_v1 \
    --template qwen \
    --finetuning_type lora \
    --lora_rank 16 \
    --lora_alpha 32 \
    --output_dir outputs/fiam-qwen-lora-v1 \
    --num_train_epochs 3 \
    --per_device_train_batch_size 2 \
    --gradient_accumulation_steps 8 \
    --learning_rate 2e-4
```

Dataset format tương thích với Alpaca — không cần chuyển đổi thêm.

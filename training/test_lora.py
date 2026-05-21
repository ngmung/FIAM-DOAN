import torch
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import PeftModel


BASE_MODEL = "Qwen/Qwen2.5-3B-Instruct"
LORA_DIR = "training/outputs/fiam-qwen2.5-3b-lora-v1"


SYSTEM_PROMPT = (
    "Bạn là FIAM Copilot. "
    "Trả lời tiếng Việt, đúng nghiệp vụ tài chính. "
    "Không bịa số liệu. "
    "Không kết luận rủi ro thu hồi cao nếu outstanding = 0đ. "
    "Phân biệt collection_risk_score và behavioral_warning_score."
)


def ask(model, tokenizer, question):
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]

    text = tokenizer.apply_chat_template(
        messages,
        tokenize=False,
        add_generation_prompt=True,
    )

    inputs = tokenizer(text, return_tensors="pt").to(model.device)

    with torch.no_grad():
        out = model.generate(
            **inputs,
            max_new_tokens=350,
            temperature=0.2,
            do_sample=True,
            repetition_penalty=1.05,
        )

    return tokenizer.decode(out[0], skip_special_tokens=True)


def main():
    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL, trust_remote_code=True)

    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    base = AutoModelForCausalLM.from_pretrained(
        BASE_MODEL,
        torch_dtype=torch.float16,
        device_map="auto",
        trust_remote_code=True,
    )

    model = PeftModel.from_pretrained(base, LORA_DIR)
    model.eval()

    questions = [
        "Khách hàng có behavioral_warning_score=84 nhưng outstanding=0đ. Có phải khách hàng rủi ro thu hồi cao nhất không?",
        "collection_risk_score khác behavioral_warning_score như thế nào?",
        "Nếu khách hàng không còn công nợ nhưng có cảnh báo hành vi cao thì có cần follow-up không?",
        "Dư nợ rủi ro cao hiện tại có phải là tổng công nợ không?",
        "Nếu dữ liệu thiếu outstanding thì có được kết luận rủi ro thu hồi không?",
    ]

    for q in questions:
        print("=" * 100)
        print("QUESTION:", q)
        print("-" * 100)
        print(ask(model, tokenizer, q))


if __name__ == "__main__":
    main()
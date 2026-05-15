"""
scripts/finetune_copilot.py
Fine-tune LLM (Mistral-7B / Llama-2-7B) với LoRA/QLoRA trên dataset FIAM.

Yêu cầu GPU: >= 16GB VRAM (RTX 3090/4090, A100, hoặc Colab Pro).
Cài đặt:
    pip install transformers peft bitsandbytes trl datasets accelerate

Chạy:
    python scripts/finetune_copilot.py
    python scripts/finetune_copilot.py --base_model mistralai/Mistral-7B-Instruct-v0.2
"""
import argparse
import json
from pathlib import Path

# ─── args ─────────────────────────────────────────────────────────────────────
parser = argparse.ArgumentParser()
parser.add_argument("--base_model", default="mistralai/Mistral-7B-Instruct-v0.2",
                    help="HuggingFace model ID. Thay bằng 'meta-llama/Llama-2-7b-chat-hf' nếu dùng LLaMA2.")
parser.add_argument("--train_file",  default="data/copilot_train.json")
parser.add_argument("--test_file",   default="data/copilot_test.json")
parser.add_argument("--output_dir",  default="models/copilot_finetuned")
parser.add_argument("--epochs",      type=int,   default=3)
parser.add_argument("--batch_size",  type=int,   default=2)
parser.add_argument("--grad_accum",  type=int,   default=8)
parser.add_argument("--lr",          type=float, default=2e-4)
parser.add_argument("--max_seq_len", type=int,   default=1024)
parser.add_argument("--lora_r",      type=int,   default=16)
parser.add_argument("--lora_alpha",  type=int,   default=32)
args = parser.parse_args()

ROOT = Path(__file__).resolve().parent.parent

# ─── imports (sau argparse để tránh chậm khi --help) ─────────────────────────
import torch
from datasets import load_dataset, Dataset
from transformers import (
    AutoTokenizer,
    AutoModelForCausalLM,
    BitsAndBytesConfig,
    TrainingArguments,
)
from peft import LoraConfig, get_peft_model, TaskType, prepare_model_for_kbit_training
from trl import SFTTrainer, DataCollatorForCompletionOnlyLM


# ─── load dataset ─────────────────────────────────────────────────────────────

def load_fiam_dataset(train_path: str, test_path: str):
    train_data = json.loads(Path(train_path).read_text(encoding="utf-8"))
    test_data  = json.loads(Path(test_path).read_text(encoding="utf-8"))
    return Dataset.from_list(train_data), Dataset.from_list(test_data)


# ─── format prompt (Alpaca-style / Mistral-Instruct) ─────────────────────────

ALPACA_TEMPLATE = (
    "### Hệ thống:\n{system}\n\n"
    "### Câu hỏi:\n{instruction}\n\n"
    "### Trả lời:\n{output}"
)

MISTRAL_TEMPLATE = (
    "<s>[INST] {system}\n\n{instruction} [/INST] {output}</s>"
)

def format_prompt(example: dict, template: str = "mistral") -> str:
    system = example.get("system", "Bạn là AI Copilot FIAM.")
    instruction = example.get("instruction", "")
    if example.get("input"):
        instruction += "\nNgữ cảnh: " + example["input"]
    output = example.get("output", "")
    if template == "mistral":
        return MISTRAL_TEMPLATE.format(system=system, instruction=instruction, output=output)
    return ALPACA_TEMPLATE.format(system=system, instruction=instruction, output=output)


def is_mistral(model_name: str) -> bool:
    return "mistral" in model_name.lower() or "mixtral" in model_name.lower()


# ─── main ─────────────────────────────────────────────────────────────────────

def main():
    print(f"[finetune] Base model : {args.base_model}")
    print(f"[finetune] Output dir : {args.output_dir}")

    template = "mistral" if is_mistral(args.base_model) else "alpaca"
    print(f"[finetune] Template   : {template}")

    # Tokenizer
    tokenizer = AutoTokenizer.from_pretrained(args.base_model, trust_remote_code=True)
    tokenizer.pad_token = tokenizer.eos_token
    tokenizer.padding_side = "right"

    # QLoRA config (4-bit quantization để chạy trên 16GB VRAM)
    bnb_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.bfloat16,
        bnb_4bit_use_double_quant=True,
    )

    # Load base model
    print("[finetune] Loading base model…")
    model = AutoModelForCausalLM.from_pretrained(
        args.base_model,
        quantization_config=bnb_config,
        device_map="auto",
        trust_remote_code=True,
    )
    model = prepare_model_for_kbit_training(model)

    # LoRA config — target attention + MLP layers
    target_modules = (
        ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]
        if is_mistral(args.base_model)
        else ["q_proj", "v_proj"]
    )
    lora_config = LoraConfig(
        r=args.lora_r,
        lora_alpha=args.lora_alpha,
        target_modules=target_modules,
        lora_dropout=0.05,
        bias="none",
        task_type=TaskType.CAUSAL_LM,
    )
    model = get_peft_model(model, lora_config)
    model.print_trainable_parameters()

    # Dataset
    train_ds, eval_ds = load_fiam_dataset(args.train_file, args.test_file)

    def format_fn(examples):
        return {"text": [format_prompt(ex, template) for ex in
                         [dict(zip(examples.keys(), vals)) for vals in zip(*examples.values())]]}

    train_ds = train_ds.map(format_fn, batched=True, remove_columns=train_ds.column_names)
    eval_ds  = eval_ds.map(format_fn, batched=True, remove_columns=eval_ds.column_names)

    # Training args
    training_args = TrainingArguments(
        output_dir=args.output_dir,
        num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch_size,
        per_device_eval_batch_size=args.batch_size,
        gradient_accumulation_steps=args.grad_accum,
        gradient_checkpointing=True,
        optim="paged_adamw_32bit",
        learning_rate=args.lr,
        lr_scheduler_type="cosine",
        warmup_ratio=0.05,
        fp16=not torch.cuda.is_bf16_supported(),
        bf16=torch.cuda.is_bf16_supported(),
        logging_steps=10,
        eval_strategy="epoch",
        save_strategy="epoch",
        load_best_model_at_end=True,
        save_total_limit=2,
        report_to="none",
        dataloader_num_workers=0,
    )

    # SFT Trainer
    trainer = SFTTrainer(
        model=model,
        tokenizer=tokenizer,
        args=training_args,
        train_dataset=train_ds,
        eval_dataset=eval_ds,
        dataset_text_field="text",
        max_seq_length=args.max_seq_len,
        packing=False,
    )

    print("[finetune] Training started…")
    trainer.train()

    # Save
    print(f"[finetune] Saving to {args.output_dir}")
    trainer.save_model(args.output_dir)
    tokenizer.save_pretrained(args.output_dir)
    print("✅ Fine-tune hoàn thành!")


# ─── inference test ───────────────────────────────────────────────────────────

def test_inference(model_dir: str = None):
    """
    Chạy sau khi fine-tune để kiểm tra chất lượng model:
        python -c "from scripts.finetune_copilot import test_inference; test_inference()"
    """
    from transformers import pipeline
    d = model_dir or args.output_dir
    print(f"[test] Loading from {d}…")
    pipe = pipeline(
        "text-generation",
        model=d,
        tokenizer=d,
        device_map="auto",
        torch_dtype=torch.bfloat16,
    )
    test_questions = [
        "Khách hàng nào quá hạn cần gọi ngay?",
        "Tổng quan công nợ hôm nay?",
        "Tôi nên làm gì để giảm nợ?",
    ]
    for q in test_questions:
        prompt = MISTRAL_TEMPLATE.format(
            system="Bạn là AI Copilot FIAM.",
            instruction=q,
            output="",
        ).rstrip("</s>").rstrip()
        out = pipe(prompt, max_new_tokens=256, do_sample=False, temperature=1.0)
        generated = out[0]["generated_text"][len(prompt):].strip()
        print(f"\nQ: {q}\nA: {generated}\n" + "─" * 60)


if __name__ == "__main__":
    main()

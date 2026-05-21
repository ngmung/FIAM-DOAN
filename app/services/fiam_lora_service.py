# app/services/fiam_lora_service.py
from __future__ import annotations

import logging
import os
import warnings
from functools import lru_cache
from typing import Optional

# ---------------------------------------------------------------------------
# Heavy ML deps are optional — they are only needed when FIAM_LORA_ENABLED=true.
# Wrapping the imports in try/except prevents backend startup crashes when
# torch / peft / transformers are not installed in the environment.
# Errors are deferred to load(), which is only called from ask().
# ---------------------------------------------------------------------------
try:
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    _DEPS_AVAILABLE = True
except ImportError:
    _DEPS_AVAILABLE = False

logger = logging.getLogger(__name__)

# Read at module-load time so they are available without env-file parsing.
# Test scripts must set these env vars BEFORE importing this module.
BASE_MODEL = os.getenv("FIAM_LORA_BASE_MODEL", "Qwen/Qwen2.5-3B-Instruct")
LORA_PATH = os.getenv("FIAM_LORA_PATH", "models/fiam_lora_v1")
MAX_NEW_TOKENS = int(os.getenv("FIAM_LORA_MAX_NEW_TOKENS", "350"))

SYSTEM_PROMPT = (
    "Bạn là FIAM Copilot, trợ lý AI tài chính doanh nghiệp. "
    "Trả lời bằng tiếng Việt, rõ ràng, đúng nghiệp vụ. "
    "Không bịa số liệu. "
    "Không tự tạo số liệu nếu dữ liệu không cung cấp. "
    "Phân biệt rõ collection_risk_score và behavioral_warning_score. "
    "Không kết luận rủi ro thu hồi cao nếu outstanding = 0đ. "
    "Dư nợ rủi ro cao không đồng nghĩa với tổng công nợ. "
    "Nếu thiếu dữ liệu, hãy nói rõ là chưa đủ dữ liệu để kết luận."
)


class FiamLoraService:
    def __init__(self) -> None:
        self.tokenizer = None
        self.model = None
        self.enabled = os.getenv("FIAM_LORA_ENABLED", "false").lower() == "true"

    # ------------------------------------------------------------------
    def is_available(self) -> bool:
        """Return True when LoRA is enabled, deps installed, and adapter exists."""
        return self.enabled and _DEPS_AVAILABLE and os.path.exists(LORA_PATH)

    # ------------------------------------------------------------------
    def load(self) -> None:
        """Lazy-load tokenizer + model. Safe to call multiple times (idempotent)."""
        if not self.enabled:
            raise RuntimeError(
                "FIAM LoRA is disabled. Set FIAM_LORA_ENABLED=true to enable it."
            )

        if not _DEPS_AVAILABLE:
            raise RuntimeError(
                "Required packages are not installed. "
                "Run: pip install torch transformers peft accelerate"
            )

        if self.model is not None and self.tokenizer is not None:
            return  # already loaded — nothing to do

        if not os.path.exists(LORA_PATH):
            raise FileNotFoundError(
                f"LoRA adapter not found at '{LORA_PATH}'. "
                "Set FIAM_LORA_PATH in .env or run the training pipeline first."
            )

        use_cuda = torch.cuda.is_available()
        if not use_cuda:
            warnings.warn(
                "FIAM LoRA: no CUDA GPU detected — loading on CPU. "
                "Inference will be very slow (30-120 s per response). "
                "This is intended for local testing only, NOT for production.",
                RuntimeWarning,
                stacklevel=2,
            )

        dtype = torch.float16 if use_cuda else torch.float32
        device_map = "auto" if use_cuda else None

        logger.info("FIAM LoRA: loading tokenizer from %s …", BASE_MODEL)
        self.tokenizer = AutoTokenizer.from_pretrained(
            BASE_MODEL,
            trust_remote_code=True,
        )
        if self.tokenizer.pad_token is None:
            self.tokenizer.pad_token = self.tokenizer.eos_token

        logger.info("FIAM LoRA: loading base model (dtype=%s) …", dtype)
        base_model = AutoModelForCausalLM.from_pretrained(
            BASE_MODEL,
            torch_dtype=dtype,
            device_map=device_map,
            trust_remote_code=True,
        )

        logger.info("FIAM LoRA: attaching adapter from %s …", LORA_PATH)
        self.model = PeftModel.from_pretrained(base_model, LORA_PATH)
        self.model.eval()

        device = next(self.model.parameters()).device
        logger.info("FIAM LoRA: ready on device=%s", device)

    # ------------------------------------------------------------------
    def ask(
        self,
        question: str,
        context: Optional[str] = None,
        temperature: float = 0.2,
    ) -> str:
        """
        Run inference and return the assistant's reply text only.

        Uses prompt-length slicing to extract only generated tokens, so the
        decoded string never includes the system/user prompt.
        """
        self.load()

        user_content = question.strip()
        if context:
            user_content += "\n\nDữ liệu ngữ cảnh:\n" + context.strip()

        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ]

        text = self.tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True,
        )

        inputs = self.tokenizer(text, return_tensors="pt")
        device = next(self.model.parameters()).device
        inputs = {k: v.to(device) for k, v in inputs.items()}

        prompt_len = inputs["input_ids"].shape[1]

        with torch.no_grad():
            output = self.model.generate(
                **inputs,
                max_new_tokens=MAX_NEW_TOKENS,
                temperature=temperature,
                do_sample=temperature > 0,
                repetition_penalty=1.05,
                pad_token_id=self.tokenizer.eos_token_id,
            )

        # Slice off the prompt tokens so we decode only the newly generated part.
        generated_tokens = output[0][prompt_len:]
        return self.tokenizer.decode(generated_tokens, skip_special_tokens=True).strip()


@lru_cache(maxsize=1)
def get_fiam_lora_service() -> FiamLoraService:
    return FiamLoraService()

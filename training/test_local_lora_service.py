#!/usr/bin/env python
"""
Manual smoke-test for FiamLoraService.

Run from the project root after activating a venv that has
torch / transformers / peft / accelerate installed:

    python training/test_local_lora_service.py

NOT meant to run in pytest CI — it loads a ~3 B-parameter model and is
intentionally slow on CPU-only machines.
"""

import os
import sys

# ── env vars MUST be set before the service module is imported ──────────────
# FiamLoraService.__init__ reads FIAM_LORA_ENABLED at construction time, so
# setting env here (before the import below) is the correct approach.
os.environ["FIAM_LORA_ENABLED"] = "true"
os.environ.setdefault("FIAM_LORA_PATH", "models/fiam_lora_v1")
os.environ.setdefault("FIAM_LORA_BASE_MODEL", "Qwen/Qwen2.5-3B-Instruct")
os.environ.setdefault("FIAM_LORA_MAX_NEW_TOKENS", "350")

# Make sure the project root is on sys.path when the script is run from the
# training/ subdirectory.
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from app.services.fiam_lora_service import get_fiam_lora_service  # noqa: E402

QUESTION = (
    "Khách hàng có behavioral_warning_score=84 nhưng outstanding=0đ. "
    "Có phải rủi ro thu hồi cao nhất không?"
)


def main() -> None:
    svc = get_fiam_lora_service()

    print(f"is_available() → {svc.is_available()}")
    print("Loading model — có thể mất vài phút trên CPU...\n")

    try:
        answer = svc.ask(QUESTION)
    except Exception as exc:
        print(f"[ERROR] {type(exc).__name__}: {exc}")
        sys.exit(1)

    print("=" * 80)
    print("QUESTION:", QUESTION)
    print("-" * 80)
    print("ANSWER  :", answer)
    print("=" * 80)


if __name__ == "__main__":
    main()

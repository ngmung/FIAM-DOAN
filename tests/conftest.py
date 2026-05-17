"""Shared pytest configuration: add app/ to sys.path for all test modules."""
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
for _d in [str(_ROOT / "app"), str(_ROOT / "app" / "services"), str(_ROOT)]:
    if _d not in sys.path:
        sys.path.insert(0, _d)

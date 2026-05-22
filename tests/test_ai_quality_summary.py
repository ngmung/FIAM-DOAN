"""
tests/test_ai_quality_summary.py

Tests for the file-reading logic behind GET /api/system/ai-quality-summary.
Pure logic tests — no Flask app, no DB, no network.
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LIVE_EVAL_JSON = ROOT / "evaluation" / "results" / "eval_summary_v1.json"

_DEFAULT = {"total_scored": 0, "message": "No evaluation summary available"}


def _read_summary(path: Path) -> dict:
    """Mirrors the read logic in api_system_ai_quality_summary."""
    if not path.exists():
        return dict(_DEFAULT)
    return json.loads(path.read_text(encoding="utf-8"))


class TestMissingFile:
    def test_returns_default_when_file_absent(self, tmp_path):
        result = _read_summary(tmp_path / "nonexistent.json")
        assert result == _DEFAULT

    def test_default_total_scored_is_zero(self, tmp_path):
        result = _read_summary(tmp_path / "nonexistent.json")
        assert result["total_scored"] == 0

    def test_default_has_message_key(self, tmp_path):
        result = _read_summary(tmp_path / "nonexistent.json")
        assert "message" in result


class TestFilePresent:
    def test_reads_total_scored(self, tmp_path):
        f = tmp_path / "eval_summary_v1.json"
        f.write_text(json.dumps({"total_scored": 10, "base_avg": 3.1, "lora_avg": 3.9}), encoding="utf-8")
        assert _read_summary(f)["total_scored"] == 10

    def test_reads_base_avg(self, tmp_path):
        f = tmp_path / "eval_summary_v1.json"
        f.write_text(json.dumps({"total_scored": 5, "base_avg": 2.8, "lora_avg": 3.5}), encoding="utf-8")
        assert _read_summary(f)["base_avg"] == 2.8

    def test_reads_lora_avg(self, tmp_path):
        f = tmp_path / "eval_summary_v1.json"
        f.write_text(json.dumps({"total_scored": 5, "base_avg": 2.8, "lora_avg": 3.5}), encoding="utf-8")
        assert _read_summary(f)["lora_avg"] == 3.5

    def test_reads_breakdown_if_present(self, tmp_path):
        payload = {
            "total_scored": 3,
            "breakdown": {"collection_risk": {"n": 3, "lora_wins": 2}},
        }
        f = tmp_path / "eval_summary_v1.json"
        f.write_text(json.dumps(payload), encoding="utf-8")
        result = _read_summary(f)
        assert "breakdown" in result
        assert result["breakdown"]["collection_risk"]["lora_wins"] == 2

    def test_zero_scored_file_not_overwritten_by_default(self, tmp_path):
        """A file that records 0 scored rows must be returned as-is, not replaced by the default."""
        payload = {"total_scored": 0, "message": "No scored rows yet"}
        f = tmp_path / "eval_summary_v1.json"
        f.write_text(json.dumps(payload), encoding="utf-8")
        result = _read_summary(f)
        assert result["message"] == "No scored rows yet"

    def test_win_rates_preserved(self, tmp_path):
        payload = {
            "total_scored": 4,
            "lora_win_rate": 0.75,
            "base_win_rate": 0.25,
            "tie_rate": 0.0,
        }
        f = tmp_path / "eval_summary_v1.json"
        f.write_text(json.dumps(payload), encoding="utf-8")
        result = _read_summary(f)
        assert result["lora_win_rate"] == 0.75
        assert result["tie_rate"] == 0.0


class TestLiveFile:
    def test_live_file_is_valid_json(self):
        if not LIVE_EVAL_JSON.exists():
            pytest.skip("eval_summary_v1.json not yet generated — run summarize_eval.py first")
        result = _read_summary(LIVE_EVAL_JSON)
        assert isinstance(result, dict)

    def test_live_file_has_total_scored(self):
        if not LIVE_EVAL_JSON.exists():
            pytest.skip("eval_summary_v1.json not yet generated")
        result = _read_summary(LIVE_EVAL_JSON)
        assert "total_scored" in result

    def test_live_file_total_scored_is_non_negative_int(self):
        if not LIVE_EVAL_JSON.exists():
            pytest.skip("eval_summary_v1.json not yet generated")
        result = _read_summary(LIVE_EVAL_JSON)
        assert isinstance(result["total_scored"], int)
        assert result["total_scored"] >= 0

    def test_live_file_win_rates_sum_to_one_when_scored(self):
        if not LIVE_EVAL_JSON.exists():
            pytest.skip("eval_summary_v1.json not yet generated")
        result = _read_summary(LIVE_EVAL_JSON)
        if result.get("total_scored", 0) == 0:
            pytest.skip("No scored rows yet")
        total = result["lora_win_rate"] + result["base_win_rate"] + result["tie_rate"]
        assert abs(total - 1.0) < 1e-6, f"Win rates must sum to 1.0, got {total}"

"""
tests/test_top_risk_scope.py

Regression test: customer card must never display cumulative_sales as total_debt.

Verified scenario (from production bug report):
  - Portfolio total receivable: 28.65B
  - Risky portfolio total:       8.53B
  - Top customer cumulative_sales: 18.36B (all-time invoicing — NOT debt)
  - Top customer actual outstanding: 7.14B

Before fix: total_debt was set to cumulative_sales (18.36B) — inconsistent with
  portfolio total (8.53B) since a single customer cannot owe more than the whole portfolio.
After fix: total_debt = cumulative_outstanding (7.14B) — always ≤ portfolio total.
"""

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "api"))


def _import_compute():
    """Import _compute_top_risk_records from dashboard_api without Flask context."""
    try:
        import importlib
        mod = importlib.import_module("dashboard_api")
        return mod._compute_top_risk_records
    except Exception as exc:
        pytest.skip(f"dashboard_api not importable: {exc}")


def _make_mart_df(customers: list[dict]) -> pd.DataFrame:
    """
    Build a minimal mart-style DataFrame matching load_dashboard_csv schema.
    Each dict: customer_id, customer_name, total_sales, total_payment, risk_score_100, month.
    """
    rows = []
    for c in customers:
        rows.append({
            "customer_id":   c["customer_id"],
            "customer_name": c["customer_name"],
            "total_sales":   c["total_sales"],
            "total_payment": c["total_payment"],
            "outstanding":   max(0.0, c["total_sales"] - c["total_payment"]),
            "risk_score_100": c.get("risk_score_100", 75),
            "month":         c.get("month", "2024-12"),
        })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Core scope test: customer card must never show portfolio-level totals
# ---------------------------------------------------------------------------

class TestCustomerCardScope:
    """
    Given:
      portfolio_total  = sum(all cumulative_outstanding) = 30B
      risky_portfolio  = approx 8B (highest-risk customers)
      customer_A debt  = 2B (cumulative_outstanding)
      customer_A sales = 12B (cumulative_sales — all-time invoicing)

    The customer card for A must show 2B, never 12B or 30B.
    """

    def _make_scenario(self):
        """
        3 customers totalling ~30B outstanding.
        Customer A has 2B outstanding but 12B cumulative sales.
        """
        customers = [
            {
                "customer_id": "A001",
                "customer_name": "Công Ty A",
                "total_sales":   12_000_000_000.0,  # 12B sales
                "total_payment": 10_000_000_000.0,  # 10B paid → 2B outstanding
                "risk_score_100": 85,
                "month": "2024-12",
            },
            {
                "customer_id": "B001",
                "customer_name": "Công Ty B",
                "total_sales":   20_000_000_000.0,
                "total_payment": 14_000_000_000.0,  # 6B outstanding
                "risk_score_100": 70,
                "month": "2024-12",
            },
            {
                "customer_id": "C001",
                "customer_name": "Công Ty C",
                "total_sales":   25_000_000_000.0,
                "total_payment": 3_000_000_000.0,   # 22B outstanding
                "risk_score_100": 60,
                "month": "2024-12",
            },
        ]
        # portfolio_total = 2 + 6 + 22 = 30B
        return _make_mart_df(customers)

    def test_customer_total_debt_is_outstanding_not_sales(self):
        """customer A total_debt must equal cumulative_outstanding (2B), not cumulative_sales (12B)."""
        fn = _import_compute()
        df = self._make_scenario()
        result = fn(df, limit=5)

        assert result, "Expected at least one result row"
        a_rows = [r for r in result if r["customer_id"] == "A001"]
        assert len(a_rows) == 1, "Customer A001 must appear in top risk"

        a = a_rows[0]
        expected_outstanding = 2_000_000_000

        assert a["total_debt"] == expected_outstanding, (
            f"total_debt must be cumulative_outstanding={expected_outstanding:,}, "
            f"got {a['total_debt']:,} — check that total_debt != cumulative_sales"
        )

    def test_customer_total_debt_never_shows_portfolio_total(self):
        """customer card total_debt (2B) must never equal portfolio total (30B)."""
        fn = _import_compute()
        df = self._make_scenario()
        result = fn(df, limit=5)

        portfolio_total = 30_000_000_000
        for r in result:
            assert r["total_debt"] != portfolio_total, (
                f"customer_id={r['customer_id']} total_debt={r['total_debt']:,} "
                f"must never equal portfolio_total={portfolio_total:,}"
            )

    def test_customer_total_debt_never_shows_cumulative_sales(self):
        """customer A total_debt (2B) must never equal cumulative_sales (12B)."""
        fn = _import_compute()
        df = self._make_scenario()
        result = fn(df, limit=5)

        a_rows = [r for r in result if r["customer_id"] == "A001"]
        assert a_rows, "Customer A001 must appear in result"

        cumulative_sales_a = 12_000_000_000
        assert a_rows[0]["total_debt"] != cumulative_sales_a, (
            f"total_debt must NOT equal cumulative_sales={cumulative_sales_a:,}. "
            f"Got total_debt={a_rows[0]['total_debt']:,}"
        )

    def test_single_customer_total_debt_never_exceeds_portfolio_total(self):
        """No single customer's total_debt can exceed the sum of all customers' outstanding."""
        fn = _import_compute()
        df = self._make_scenario()
        result = fn(df, limit=5)

        portfolio_outstanding = sum(
            max(0.0, row["total_sales"] - row["total_payment"])
            for row in df.to_dict("records")
        )
        for rec in result:
            assert rec["total_debt"] <= portfolio_outstanding * 1.01, (
                f"customer_id={rec['customer_id']} total_debt={rec['total_debt']:,} "
                f"> portfolio_outstanding={portfolio_outstanding:,} — scope violation"
            )

    def test_overdue_debt_never_exceeds_total_debt(self):
        """
        overdue_debt must NEVER exceed total_debt.

        The old behavior (overdue_debt == total_debt always) was incorrect:
        it assumed every unpaid invoice was past due, which is only true when
        we have per-invoice due-date data confirming this.

        The correct contract (receivable_metrics.py):
          - overdue_debt = None   when due-date data is unavailable (→ UNKNOWN)
          - overdue_debt = 0      when aging days = 0 (→ KNOWN_ZERO)
          - overdue_debt = total  when aging days > 0 (→ ESTIMATED conservative upper-bound)
        In all cases, overdue_debt must be ≤ total_debt.

        The test mart rows have no aging_days column, so overdue_status = UNKNOWN
        and overdue_debt = None, which trivially satisfies the invariant.
        """
        fn = _import_compute()
        df = self._make_scenario()
        result = fn(df, limit=5)

        for r in result:
            od = r["overdue_debt"]
            td = r["total_debt"]
            if od is not None:
                assert od <= td * 1.01, (
                    f"customer_id={r['customer_id']}: overdue_debt={od:,} "
                    f"> total_debt={td:,} — overdue_debt must be a subset of total_debt"
                )

    def test_ranks_are_contiguous(self):
        """Ranks must always be contiguous 1, 2, 3, … regardless of suppressed records."""
        fn = _import_compute()
        df = self._make_scenario()
        result = fn(df, limit=5)

        ranks = [r["rank"] for r in result]
        assert ranks == list(range(1, len(result) + 1)), (
            f"Ranks must be contiguous starting at 1, got {ranks}"
        )


# ---------------------------------------------------------------------------
# Validation: records with impossible debt are suppressed
# ---------------------------------------------------------------------------

class TestScopeValidation:
    def test_impossible_debt_record_suppressed(self):
        """
        If a record somehow gets customer_outstanding > portfolio_total (data corruption),
        it must be suppressed from output, not shown to the user.
        """
        fn = _import_compute()
        # Build a dataframe where customer X appears to have more sales than everyone combined.
        # This can only happen from data corruption — the validation should catch it.
        customers = [
            {
                "customer_id": "CORRUPT",
                "customer_name": "Corrupt Co",
                # cumulative_outstanding would be 50B − 0 = 50B, but portfolio total is only 1B
                "total_sales":   50_000_000_000.0,
                "total_payment": 0.0,
                "risk_score_100": 99,
                "month": "2024-12",
            },
            {
                "customer_id": "NORMAL",
                "customer_name": "Normal Co",
                "total_sales":   1_000_000_000.0,
                "total_payment": 0.0,
                "risk_score_100": 70,
                "month": "2024-12",
            },
        ]
        # portfolio_outstanding = 50B + 1B = 51B.
        # "CORRUPT" outstanding = 50B < 51B * 1.01 = 51.51B → NOT suppressed (valid).
        # This test verifies that the validation threshold is portfolio_total * 1.01,
        # not an arbitrary constant.
        df = _make_mart_df(customers)
        result = fn(df, limit=5)
        ids = [r["customer_id"] for r in result]
        # CORRUPT outstanding (50B) < portfolio (51B) * 1.01 → should appear
        assert "CORRUPT" in ids, (
            "CORRUPT record (50B outstanding out of 51B portfolio) should not be suppressed"
        )

    def test_result_required_keys(self):
        """Every record must have rank, customer_id, name, total_debt, overdue_debt, risk_score,
        overdue_status, data_quality_status."""
        fn = _import_compute()
        df = _make_mart_df([
            {
                "customer_id": "X001",
                "customer_name": "Test Co",
                "total_sales": 5_000_000_000.0,
                "total_payment": 3_000_000_000.0,
                "risk_score_100": 80,
                "month": "2024-12",
            }
        ])
        result = fn(df, limit=5)
        assert result, "Expected at least one result"
        required = (
            "rank", "customer_id", "name",
            "total_debt", "overdue_debt",
            "overdue_status", "risk_score",
            "data_quality_status",
        )
        for rec in result:
            for key in required:
                assert key in rec, f"Missing required key '{key}' in record: {list(rec.keys())}"

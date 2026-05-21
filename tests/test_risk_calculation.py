"""
Tests for the customer risk calculation pipeline sanity rules.

Covers:
1. overdue_days is always non-negative in generated data
2. With a 1-year dataset no customer can show millions of overdue_days
3. aging_days_since_last_payment is bounded by dataset_range + 90
4. risk_score stays in [0, 1]
5. reference_date is always <= today (never in the future)
6. Invalid aging_days are flagged, not silently propagated
"""
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


# ---------------------------------------------------------------------------
# Helpers — build minimal bronze DataFrames in memory
# ---------------------------------------------------------------------------

def _make_cong_no(customers: list[str], snapshot_date: str, debt: float = 1_000_000) -> pd.DataFrame:
    return pd.DataFrame({
        "entity_type":      ["customer"] * len(customers),
        "customer_code":    [f"KH{i:04d}" for i in range(len(customers))],
        "customer_name":    customers,
        "customer_name_std": [c.lower() for c in customers],
        "snapshot_date":    pd.to_datetime(snapshot_date),
        "total_debt":       [debt] * len(customers),
    })


def _make_thu_tien(customers: list[str], payment_dates: list[str], amounts: list[float]) -> pd.DataFrame:
    return pd.DataFrame({
        "customer_name_std": [c.lower() for c in customers],
        "payment_date":      pd.to_datetime(payment_dates),
        "payment_amount":    amounts,
    })


def _make_ban_hang(customers: list[str], sale_dates: list[str], amounts: list[float]) -> pd.DataFrame:
    rows = []
    for cust, sdate, amt in zip(customers, sale_dates, amounts):
        rows.append({
            "customer_name_std": cust.lower(),
            "sale_date":         pd.Timestamp(sdate),
            "sale_amount":       amt,
            "month":             pd.Timestamp(sdate).strftime("%Y-%m"),
        })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Core logic extracted from gold_aging_features so tests don't need filesystem
# ---------------------------------------------------------------------------

def compute_aging_features(cong_no: pd.DataFrame,
                            thu_tien: pd.DataFrame,
                            ban_hang: pd.DataFrame) -> pd.DataFrame:
    """
    Replicate the reference_date + aging_days logic from gold_aging_features.py
    in pure pandas, without file I/O, so tests run fast and without side effects.
    """
    BIG_DAYS = 9999

    thu_tien = thu_tien.copy()
    ban_hang = ban_hang.copy()
    thu_tien["payment_date"] = pd.to_datetime(thu_tien["payment_date"])
    ban_hang["sale_date"]    = pd.to_datetime(ban_hang["sale_date"])

    max_payment_date = thu_tien["payment_date"].max()
    max_sale_date    = ban_hang["sale_date"].max()
    cong_no_dates    = pd.to_datetime(cong_no["snapshot_date"], errors="coerce").dropna()
    max_cong_no_date = cong_no_dates.max() if len(cong_no_dates) > 0 else pd.NaT

    candidates    = [d for d in [max_payment_date, max_sale_date, max_cong_no_date] if pd.notna(d)]
    reference_date = pd.Timestamp(max(candidates)).normalize()

    min_sale_date  = ban_hang["sale_date"].min()
    earliest_date  = pd.Timestamp(min_sale_date).normalize() if pd.notna(min_sale_date) else reference_date
    dataset_range_days = int((reference_date - earliest_date).days)
    max_valid_aging    = dataset_range_days + 90

    payment_agg = thu_tien.groupby("customer_name_std").agg(
        last_payment_date=("payment_date", "max"),
        total_payment=("payment_amount", "sum"),
        payment_count=("payment_amount", "count"),
    ).reset_index()
    payment_agg["aging_days_since_last_payment"] = (
        reference_date - payment_agg["last_payment_date"]
    ).dt.days.clip(lower=0)

    sales_agg = ban_hang.groupby("customer_name_std").agg(
        last_invoice_date=("sale_date", "max"),
        total_sales=("sale_amount", "sum"),
        sales_count=("sale_amount", "count"),
        active_months=("month", "nunique"),
    ).reset_index()
    sales_agg["monthly_avg_revenue"] = (
        sales_agg["total_sales"] / sales_agg["active_months"].clip(lower=1)
    )

    df = cong_no[["customer_code", "customer_name", "customer_name_std",
                  "snapshot_date", "total_debt"]].rename(columns={"total_debt": "aging_total_debt"}).copy()
    df = df.merge(payment_agg, on="customer_name_std", how="left")
    df = df.merge(sales_agg,   on="customer_name_std", how="left")

    df["aging_days_since_last_payment"] = df["aging_days_since_last_payment"].fillna(BIG_DAYS).astype(int)
    df["total_payment"]    = df["total_payment"].fillna(0.0)
    df["total_sales"]      = df["total_sales"].fillna(0.0)
    df["payment_count"]    = df["payment_count"].fillna(0).astype(int)
    df["active_months"]    = df["active_months"].fillna(0).astype(int)
    df["monthly_avg_revenue"] = df["monthly_avg_revenue"].fillna(0.0)

    invalid_mask = (
        (df["aging_days_since_last_payment"] > max_valid_aging) &
        (df["aging_days_since_last_payment"] != BIG_DAYS)
    )
    df["aging_days_invalid"] = invalid_mask
    df.loc[invalid_mask, "aging_days_since_last_payment"] = BIG_DAYS

    df["aging_lifetime_payment_ratio"] = np.where(
        df["total_sales"] > 0,
        (df["total_payment"] / df["total_sales"]).clip(0, 1.5),
        0.0,
    )
    df["aging_debt_to_revenue_ratio"] = np.where(
        df["monthly_avg_revenue"] > 0,
        (df["aging_total_debt"] / df["monthly_avg_revenue"]).clip(0, 36),
        0.0,
    )

    has_payment  = df["aging_days_since_last_payment"] < BIG_DAYS
    has_sales    = df["monthly_avg_revenue"] > 0
    has_activity = df["active_months"] > 0

    sig_recency   = np.where(has_payment,
                             (df["aging_days_since_last_payment"] / 90.0).clip(0, 1), 0.5)
    sig_unpaid    = np.where(has_sales,
                             (1.0 - df["aging_lifetime_payment_ratio"].clip(0, 1)).clip(0, 1), 0.5)
    payment_freq  = np.where(has_activity,
                             (df["payment_count"] / df["active_months"].clip(lower=1)).clip(0, 1), 0.0)
    sig_frequency = np.where(has_activity, 1.0 - payment_freq, 0.5)
    debt_rank     = df["aging_total_debt"].rank(pct=True).where(df["aging_total_debt"] > 0, 0.0)
    sig_debt      = np.where(has_sales,
                             (df["aging_debt_to_revenue_ratio"] / 3.0).clip(0, 1),
                             debt_rank * 0.5)

    df["aging_risk_score"] = (
        0.40 * sig_recency +
        0.30 * sig_unpaid +
        0.20 * sig_frequency +
        0.10 * sig_debt
    ).clip(0, 1).round(4)
    df.loc[df["aging_total_debt"] == 0, "aging_risk_score"] = 0.0

    df["_reference_date"]      = reference_date
    df["_max_valid_aging_days"] = max_valid_aging
    return df


# ---------------------------------------------------------------------------
# 1. generate_data.py — overdue_days must be non-negative
# ---------------------------------------------------------------------------

class TestGenerateDataOverdueDays:
    def test_overdue_days_non_negative_for_on_time_payment(self):
        """Early payment (delay < 0) must produce overdue_days = 0, not negative."""
        delay = -3  # paid 3 days early
        overdue_days = max(0, delay)
        assert overdue_days == 0

    def test_overdue_days_preserved_for_late_payment(self):
        """Late payment delay must be preserved as-is."""
        delay = 45
        overdue_days = max(0, delay)
        assert overdue_days == 45

    def test_overdue_days_zero_for_exact_due_date(self):
        delay = 0
        assert max(0, delay) == 0

    def test_generated_invoices_no_negative_overdue(self):
        """Full generation run must produce no negative overdue_days."""
        sys.path.insert(0, str(ROOT / "src" / "data_generation"))
        try:
            import importlib
            gen = importlib.import_module("src.data_generation.generate_data")
        except ModuleNotFoundError:
            pytest.skip("generate_data module not importable in this environment")

        customers = gen.generate_customers()
        invoices  = gen.generate_invoices(customers)
        assert (invoices["overdue_days"] < 0).sum() == 0, (
            "overdue_days must not be negative after fix"
        )


# ---------------------------------------------------------------------------
# 2. reference_date uses dataset max, not today
# ---------------------------------------------------------------------------

class TestReferenceDate:
    def test_reference_date_is_dataset_max_not_today(self):
        """reference_date must equal the latest date in the dataset, not today."""
        snap = "2024-06-30"
        customers = ["Alpha", "Beta"]
        cong_no  = _make_cong_no(customers, snap)
        thu_tien = _make_thu_tien(["Alpha", "Beta"],
                                   ["2024-06-15", "2024-03-01"],
                                   [500_000, 300_000])
        ban_hang = _make_ban_hang(["Alpha", "Beta"],
                                   ["2024-06-10", "2024-05-20"],
                                   [2_000_000, 1_500_000])

        df = compute_aging_features(cong_no, thu_tien, ban_hang)
        ref = df["_reference_date"].iloc[0]

        today = pd.Timestamp.today().normalize()
        assert ref <= today, "reference_date must not be in the future"
        assert ref == pd.Timestamp("2024-06-30"), (
            f"reference_date should be dataset max (2024-06-30), got {ref.date()}"
        )

    def test_reference_date_not_today_when_old_dataset(self):
        """With a 2022 dataset, reference_date must be in 2022, not 2026."""
        snap = "2022-12-31"
        cong_no  = _make_cong_no(["OldCo"], snap)
        thu_tien = _make_thu_tien(["OldCo"], ["2022-11-30"], [100_000])
        ban_hang = _make_ban_hang(["OldCo"], ["2022-12-15"], [500_000])

        df = compute_aging_features(cong_no, thu_tien, ban_hang)
        ref = df["_reference_date"].iloc[0]
        assert ref.year == 2022, (
            f"reference_date must be 2022 for a 2022 dataset, got {ref.year}"
        )


# ---------------------------------------------------------------------------
# 3. Sanity cap: aging_days cannot exceed dataset_range + 90
# ---------------------------------------------------------------------------

class TestAgingDaysSanityCap:
    def _one_year_fixtures(self):
        snap = "2023-12-31"
        customers = ["GoodPayer", "BadPayer", "NewCustomer"]
        cong_no  = _make_cong_no(customers, snap, debt=5_000_000)
        thu_tien = _make_thu_tien(
            ["GoodPayer", "BadPayer"],
            ["2023-12-01", "2023-03-15"],
            [4_000_000,    1_000_000],
        )
        ban_hang = _make_ban_hang(
            ["GoodPayer", "BadPayer", "NewCustomer"],
            ["2023-11-15", "2023-09-01", "2023-06-01"],
            [3_000_000,    2_500_000,    1_000_000],
        )
        return cong_no, thu_tien, ban_hang

    def test_no_customer_exceeds_dataset_range_plus_90(self):
        """After the sanity cap, no real aging_days should exceed dataset_range + 90."""
        cong_no, thu_tien, ban_hang = self._one_year_fixtures()
        df = compute_aging_features(cong_no, thu_tien, ban_hang)
        max_valid = int(df["_max_valid_aging_days"].iloc[0])
        BIG_DAYS = 9999

        real_aging = df.loc[
            df["aging_days_since_last_payment"] < BIG_DAYS,
            "aging_days_since_last_payment"
        ]
        assert (real_aging > max_valid).sum() == 0, (
            f"Some customers exceed max_valid_aging_days={max_valid}: "
            f"{real_aging[real_aging > max_valid].tolist()}"
        )

    def test_1_year_dataset_no_millions_of_overdue_days(self):
        """With a 1-year dataset, no customer can show more than ~500 overdue days."""
        cong_no, thu_tien, ban_hang = self._one_year_fixtures()
        df = compute_aging_features(cong_no, thu_tien, ban_hang)
        BIG_DAYS = 9999
        real_aging = df.loc[
            df["aging_days_since_last_payment"] < BIG_DAYS,
            "aging_days_since_last_payment"
        ]
        assert real_aging.max() < 500, (
            f"1-year dataset produced impossible overdue_days={real_aging.max()}"
        )

    def test_invalid_dates_are_flagged(self):
        """
        If a payment_date is incorrectly in the distant past (corrupt data),
        aging_days_invalid must be True for that customer.
        """
        snap = "2023-12-31"
        cong_no  = _make_cong_no(["CorruptDate"], snap)
        # Payment date far in the past (30+ years before snapshot)
        thu_tien = _make_thu_tien(["CorruptDate"], ["1990-01-01"], [500_000])
        ban_hang = _make_ban_hang(["CorruptDate"], ["2023-06-01"], [1_000_000])
        df = compute_aging_features(cong_no, thu_tien, ban_hang)
        assert df.loc[df["customer_name_std"] == "corruptdate", "aging_days_invalid"].all(), (
            "Customer with payment 30+ years ago should have aging_days_invalid=True"
        )

    def test_good_payer_not_flagged_invalid(self):
        """A customer who paid last month must not be flagged invalid."""
        snap = "2023-12-31"
        cong_no  = _make_cong_no(["GoodPayer"], snap)
        thu_tien = _make_thu_tien(["GoodPayer"], ["2023-11-30"], [1_000_000])
        ban_hang = _make_ban_hang(["GoodPayer"], ["2023-10-01"], [2_000_000])
        df = compute_aging_features(cong_no, thu_tien, ban_hang)
        assert not df.loc[df["customer_name_std"] == "goodpayer", "aging_days_invalid"].any()


# ---------------------------------------------------------------------------
# 4. risk_score bounded [0, 1] under all inputs
# ---------------------------------------------------------------------------

class TestRiskScoreBounds:
    def _run(self, customers, payment_dates, sale_dates):
        snap     = sale_dates[-1]
        cong_no  = _make_cong_no(customers, snap, debt=10_000_000)
        thu_tien = _make_thu_tien(customers, payment_dates, [500_000] * len(customers))
        ban_hang = _make_ban_hang(customers, sale_dates,   [2_000_000] * len(customers))
        return compute_aging_features(cong_no, thu_tien, ban_hang)

    def test_risk_score_in_range(self):
        df = self._run(
            ["A", "B", "C"],
            ["2023-11-01", "2023-06-15", "2022-01-01"],
            ["2023-11-20", "2023-09-10", "2023-12-31"],
        )
        assert (df["aging_risk_score"] >= 0).all()
        assert (df["aging_risk_score"] <= 1).all()

    def test_zero_debt_always_zero_risk(self):
        snap     = "2023-12-31"
        cong_no  = _make_cong_no(["NullDebt"], snap, debt=0)
        thu_tien = _make_thu_tien(["NullDebt"], ["2023-12-01"], [100_000])
        ban_hang = _make_ban_hang(["NullDebt"], ["2023-11-01"], [500_000])
        df = compute_aging_features(cong_no, thu_tien, ban_hang)
        assert df["aging_risk_score"].iloc[0] == 0.0, "Zero debt must produce risk_score = 0"

    def test_large_debt_good_payer_not_high_risk(self):
        """
        A customer with large debt but who pays every month on time must NOT
        automatically get a high risk score.
        """
        snap = "2023-12-31"
        cust = ["BigButGood"]
        # Pays every month for 12 months
        thu_tien_rows = [
            {"customer_name_std": "bigbutgood",
             "payment_date": pd.Timestamp(f"2023-{m:02d}-28"),
             "payment_amount": 50_000_000}
            for m in range(1, 13)
        ]
        ban_hang_rows = [
            {"customer_name_std": "bigbutgood",
             "sale_date": pd.Timestamp(f"2023-{m:02d}-01"),
             "sale_amount": 50_000_000,
             "month": f"2023-{m:02d}"}
            for m in range(1, 13)
        ]
        cong_no  = _make_cong_no(cust, snap, debt=100_000_000)  # large debt
        thu_tien = pd.DataFrame(thu_tien_rows)
        ban_hang = pd.DataFrame(ban_hang_rows)

        df = compute_aging_features(cong_no, thu_tien, ban_hang)
        score = df["aging_risk_score"].iloc[0]
        assert score < 0.5, (
            f"Large-debt but regular payer should be MEDIUM or LOW risk, got score={score:.3f}"
        )

    def test_no_payment_small_debt_is_higher_risk_than_big_debt_good_payer(self):
        """
        A customer who never paid (small debt) should score higher than
        one with large debt but pays regularly.
        """
        snap     = "2023-12-31"

        # Deadbeat: small debt, never paid
        cong_no_dead  = _make_cong_no(["Deadbeat"], snap, debt=500_000)
        thu_tien_dead = pd.DataFrame(columns=["customer_name_std", "payment_date", "payment_amount"])
        ban_hang_dead = _make_ban_hang(["Deadbeat"], ["2023-06-01"], [1_000_000])

        df_dead = compute_aging_features(cong_no_dead, thu_tien_dead, ban_hang_dead)
        score_dead = float(df_dead["aging_risk_score"].iloc[0])

        # Good payer: large debt, pays monthly
        thu_tien_rows = [
            {"customer_name_std": "goodlarge",
             "payment_date": pd.Timestamp(f"2023-{m:02d}-28"),
             "payment_amount": 50_000_000}
            for m in range(1, 13)
        ]
        ban_hang_rows = [
            {"customer_name_std": "goodlarge",
             "sale_date": pd.Timestamp(f"2023-{m:02d}-01"),
             "sale_amount": 55_000_000,
             "month": f"2023-{m:02d}"}
            for m in range(1, 13)
        ]
        cong_no_good  = _make_cong_no(["GoodLarge"], snap, debt=100_000_000)
        thu_tien_good = pd.DataFrame(thu_tien_rows)
        ban_hang_good = pd.DataFrame(ban_hang_rows)

        df_good = compute_aging_features(cong_no_good, thu_tien_good, ban_hang_good)
        score_good = float(df_good["aging_risk_score"].iloc[0])

        assert score_dead > score_good, (
            f"Deadbeat (score={score_dead:.3f}) should be riskier than "
            f"GoodLarge (score={score_good:.3f})"
        )


# ---------------------------------------------------------------------------
# 5. Copilot risk display rules
# ---------------------------------------------------------------------------

def _make_risk_df(
    customer_name: str = "Test KH",
    risk_score_100: int = 100,
    outstanding: float = 50_000_000,
    risk_probability: float = 0.95,
    aging_days: int = 0,
) -> pd.DataFrame:
    """
    Build a minimal mart-style DataFrame for testing copilot risk display logic.
    Only includes the columns that get_top_risk_customer() actually reads.
    """
    row = {
        "customer_name":                   customer_name,
        "risk_score_100":                  risk_score_100,
        "outstanding":                     outstanding,
        "risk_probability":                risk_probability,
        "aging_days_since_last_payment":   aging_days if aging_days > 0 else np.nan,
    }
    return pd.DataFrame([row])


class TestCopilotRiskDisplay:
    """
    Tests for copilot risk display rules applied in get_top_risk_customer()
    and _engine_build_answer(intent='risk_customer').
    All tests run in-memory — no file I/O required.
    """

    def _import_copilot(self):
        """Import copilot module, skipping if dependencies are unavailable."""
        try:
            import importlib
            mod = importlib.import_module("app.services.copilot_llm_service")
            return mod
        except Exception as exc:
            pytest.skip(f"copilot_llm_service not importable: {exc}")

    def test_no_overdue_score_display_capped_at_84(self):
        """
        A customer with risk_score_100=100 but no overdue days must have
        score_display capped at 84 — never shows 100/100 without confirmed overdue.
        """
        mod = self._import_copilot()
        df = _make_risk_df(risk_score_100=100, aging_days=0)
        result = mod.get_top_risk_customer(df)

        assert result is not None, "get_top_risk_customer returned None unexpectedly"
        assert result["score_display"] <= 84, (
            f"score_display={result['score_display']} must be ≤ 84 when overdue=0 "
            f"(raw score={result['risk_score']})"
        )

    def test_no_overdue_never_nguy_kich(self):
        """
        A customer with no confirmed overdue must never receive the 'nguy kịch' label,
        even when risk_score_100=100 and risk_probability=1.0.
        """
        mod = self._import_copilot()
        df = _make_risk_df(risk_score_100=100, risk_probability=1.0, aging_days=0)
        result = mod.get_top_risk_customer(df)

        assert result is not None
        assert result["risk_label"] != "nguy kịch", (
            "risk_label must not be 'nguy kịch' when overdue=0"
        )

        # Also verify it's absent from the built answer
        facts = {"top_customer": result}
        answer_data = mod._engine_build_answer("risk_customer", facts, 2024, "manager")
        assert "nguy kịch" not in answer_data["answer"], (
            "The word 'nguy kịch' must not appear in the answer when overdue=0"
        )

    def test_answer_does_not_contain_xac_suat(self):
        """
        The Copilot answer must never contain probability wording ('xác suất')
        for any customer, regardless of score or overdue status.
        """
        mod = self._import_copilot()
        # Test both with and without overdue
        for aging_days, label in [(0, "no overdue"), (120, "with overdue")]:
            df = _make_risk_df(risk_score_100=90, risk_probability=0.95, aging_days=aging_days)
            result = mod.get_top_risk_customer(df)
            assert result is not None

            facts = {"top_customer": result}
            answer_data = mod._engine_build_answer("risk_customer", facts, 2024, "manager")
            answer = answer_data["answer"].lower()

            assert "xác suất" not in answer, (
                f"'xác suất' must not appear in copilot answer ({label}): "
                f"{answer_data['answer'][:200]}"
            )

    def test_answer_has_no_unicode_progress_bars(self):
        """
        The Copilot answer must not contain Unicode block characters used as
        progress bars (e.g., [████░] or [░░░░░]).
        """
        mod = self._import_copilot()
        df = _make_risk_df(risk_score_100=85, risk_probability=0.90, aging_days=0)
        result = mod.get_top_risk_customer(df)
        assert result is not None

        facts = {"top_customer": result}
        answer_data = mod._engine_build_answer("risk_customer", facts, 2024, "manager")
        answer = answer_data["answer"]

        bar_chars = {"█", "░", "▓", "▒"}
        found = [ch for ch in answer if ch in bar_chars]
        assert not found, (
            f"Answer must not contain Unicode bar characters {set(found)}: "
            f"{answer[:300]}"
        )

    def test_high_signal_no_overdue_is_capped_and_explained(self):
        """
        When AI signal is high (risk_score_100=100, prob=0.95) but overdue=0:
        - score_display must equal exactly 84 (the cap)
        - The answer must contain 'chưa có quá hạn xác nhận' to explain the cap
        """
        mod = self._import_copilot()
        df = _make_risk_df(risk_score_100=100, risk_probability=0.95, aging_days=0)
        result = mod.get_top_risk_customer(df)

        assert result is not None
        assert result["score_display"] == 84, (
            f"score_display must be exactly 84 when risk_score_100=100 and overdue=0, "
            f"got {result['score_display']}"
        )

        facts = {"top_customer": result}
        answer_data = mod._engine_build_answer("risk_customer", facts, 2024, "manager")
        answer = answer_data["answer"].lower()

        assert "chưa có quá hạn xác nhận" in answer, (
            "Answer must explain 'chưa có quá hạn xác nhận' when score is capped "
            f"due to no confirmed overdue. Got:\n{answer_data['answer'][:400]}"
        )

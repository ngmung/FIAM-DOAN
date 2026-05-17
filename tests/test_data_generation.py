"""
Tầng Sinh dữ liệu thô — Test Suite (Data Generation Layer)
File: tests/test_data_generation.py

Phạm vi kiểm thử (4 nhóm):
  1. Cấu trúc output — 5 bảng nguồn chuẩn đặc tả
  2. Tính toàn vẹn & phân phối dữ liệu
  3. Tính thực tế ngành (Business Realism)
  4. Tính tái lập (Reproducibility / Random Seed)

Chạy độc lập:
  python tests/test_data_generation.py
Chạy qua pytest:
  pytest tests/test_data_generation.py -v --tb=short
"""

import logging
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.stdout.reconfigure(encoding="utf-8")

# ── sys.path — thêm src/data_generation để import generate_data ──────────────────────
ROOT = Path(__file__).resolve().parents[1]
_GEN_DIR = ROOT / "src" / "data_generation"
if str(_GEN_DIR) not in sys.path:
    sys.path.insert(0, str(_GEN_DIR))

log = logging.getLogger(__name__)

# ── Kiểm tra import ở module level — skip toàn bộ nếu thiếu module ──────────────────
try:
    import generate_data as _probe

    _HAS_MODULE = True
except ImportError as _import_err:
    _HAS_MODULE = False
    log.warning("generate_data không importable: %s", _import_err)

pytestmark = pytest.mark.skipif(
    not _HAS_MODULE,
    reason="src/data_generation/generate_data.py không importable — kiểm tra sys.path",
)

# ── Hằng số tham chiếu (đọc từ module khi có, fallback khi skip) ─────────────────────
if _HAS_MODULE:
    _SEED = _probe.SEED
    _N_CUSTOMERS = _probe.N_CUSTOMERS
    _N_MONTHS = _probe.N_MONTHS
    _AVG_INVOICES = _probe.AVG_INVOICES
else:
    _SEED, _N_CUSTOMERS, _N_MONTHS, _AVG_INVOICES = 42, 500, 36, 20

_MIN_INVOICES = 300_000  # ngưỡng cứng trong generate_data assert
_TARGET_INVOICES = _N_CUSTOMERS * _N_MONTHS * _AVG_INVOICES  # ~360 000
_STAT_TOL = 0.07  # ±7 % dung sai thống kê cho kiểm tra xác suất
_Q4_MONTHS = frozenset([10, 11, 12])
_TET_MONTHS = frozenset([1, 2])
_BASELINE_MONTHS = frozenset(range(3, 10))  # Tháng 3–9 — không bị mùa vụ


# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                          FIXTURES (Session-scoped)                         ║
# ╚══════════════════════════════════════════════════════════════════════════════╝


@pytest.fixture(scope="session")
def gen():
    """Trả về module generate_data — import một lần cho cả session."""
    import generate_data as gd

    return gd


@pytest.fixture(scope="session")
def customers(gen):
    """Bảng customers — sinh một lần, tái dùng cho toàn session."""
    np.random.seed(gen.SEED)
    df = gen.generate_customers()
    log.info("Fixture customers: %d dòng, cột=%s", len(df), list(df.columns))
    return df


@pytest.fixture(scope="session")
def invoices(gen, customers):
    """Bảng invoices — phụ thuộc vào customers để giữ đúng thứ tự RNG."""
    df = gen.generate_invoices(customers)
    log.info("Fixture invoices: %d dòng", len(df))
    return df


@pytest.fixture(scope="session")
def payment_history(gen, invoices):
    """Bảng payment_history — lọc từ invoices đã thanh toán."""
    df = gen.generate_payment_history(invoices)
    log.info("Fixture payment_history: %d dòng", len(df))
    return df


@pytest.fixture(scope="session")
def invoices_enriched(customers, invoices):
    """invoices JOIN customers để lấy industry & customer_profile."""
    return invoices.merge(
        customers[["customer_id", "industry", "customer_profile"]],
        on="customer_id",
        how="left",
    )


# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║            1. Cấu trúc Output — 5 bảng nguồn chuẩn đặc tả                 ║
# ╚══════════════════════════════════════════════════════════════════════════════╝


class TestOutputStructure:
    """Kiểm tra schema và tính toàn vẹn khoá của 5 bảng nguồn."""

    def test_customers_schema(self, customers):
        required = {
            "customer_id",
            "customer_name",
            "industry",
            "tier",
            "credit_limit",
            "payment_terms_day",
            "region",
            "customer_since",
            "customer_profile",
            "assigned_collector",
        }
        missing = required - set(customers.columns)
        assert not missing, f"customers thiếu cột: {sorted(missing)}"
        log.info("✅ customers schema OK")

    def test_invoices_schema(self, invoices):
        required = {
            "invoice_id",
            "customer_id",
            "invoice_date",
            "due_date",
            "invoice_amount",
            "payment_status",
            "paid_amount",
            "paid_date",
            "overdue_days",
            "invoice_type",
            "year_month",
        }
        missing = required - set(invoices.columns)
        assert not missing, f"invoices thiếu cột: {sorted(missing)}"
        log.info("✅ invoices schema OK")

    def test_payment_history_schema(self, payment_history):
        required = {
            "invoice_id",
            "customer_id",
            "payment_date",
            "amount_paid",
            "payment_method",
            "payment_ref",
        }
        missing = required - set(payment_history.columns)
        assert not missing, f"payment_history thiếu cột: {sorted(missing)}"
        log.info("✅ payment_history schema OK")

    @pytest.mark.xfail(
        reason=(
            "Bảng customer_contacts chưa có trong generate_data.py — "
            "cần bổ sung hàm generate_customer_contacts()"
        ),
    )
    def test_customer_contacts_table_exists(self, gen):
        assert hasattr(gen, "generate_customer_contacts"), (
            "generate_data.py phải khai báo hàm generate_customer_contacts() "
            "để tạo bảng thứ 4 theo đặc tả 5 bảng nguồn"
        )

    @pytest.mark.xfail(
        reason=(
            "Bảng monthly_snapshots chưa có trong generate_data.py — "
            "cần bổ sung hàm generate_monthly_snapshots()"
        ),
    )
    def test_monthly_snapshots_table_exists(self, gen):
        assert hasattr(gen, "generate_monthly_snapshots"), (
            "generate_data.py phải khai báo hàm generate_monthly_snapshots() "
            "để tạo bảng thứ 5 theo đặc tả 5 bảng nguồn"
        )

    def test_no_null_primary_keys(self, customers, invoices, payment_history):
        null_cust = customers["customer_id"].isna().sum()
        null_inv_cid = invoices["customer_id"].isna().sum()
        null_inv_id = invoices["invoice_id"].isna().sum()
        null_ph_id = payment_history["invoice_id"].isna().sum()

        assert null_cust == 0, f"customers: {null_cust} null customer_id"
        assert null_inv_cid == 0, f"invoices: {null_inv_cid} null customer_id"
        assert null_inv_id == 0, f"invoices: {null_inv_id} null invoice_id"
        assert null_ph_id == 0, f"payment_history: {null_ph_id} null invoice_id"
        log.info("✅ Không có null ở cột khoá chính / khoá ngoại")

    def test_referential_integrity_invoices_customers(self, customers, invoices):
        valid_ids = set(customers["customer_id"])
        orphans = (~invoices["customer_id"].isin(valid_ids)).sum()
        assert orphans == 0, (
            f"{orphans} invoice tham chiếu customer_id không tồn tại trong bảng customers"
        )
        log.info("✅ Toàn vẹn tham chiếu invoices → customers OK")

    def test_referential_integrity_payments_invoices(self, invoices, payment_history):
        paid_ids = set(invoices[invoices["payment_status"] == "paid"]["invoice_id"])
        orphans = (~payment_history["invoice_id"].isin(paid_ids)).sum()
        assert orphans == 0, (
            f"{orphans} payment_history record tham chiếu invoice không ở trạng thái 'paid'"
        )
        log.info("✅ Toàn vẹn tham chiếu payment_history → invoices OK")

    def test_invoice_amounts_strictly_positive(self, invoices):
        bad = (invoices["invoice_amount"] <= 0).sum()
        assert bad == 0, f"{bad} invoice có invoice_amount <= 0 — vi phạm ràng buộc nghiệp vụ"

    def test_payment_status_domain(self, invoices):
        allowed = {"paid", "overdue"}
        actual = set(invoices["payment_status"].unique())
        invalid = actual - allowed
        assert not invalid, (
            f"payment_status có giá trị ngoài domain {allowed}: {invalid}"
        )

    def test_invoice_id_unique(self, invoices):
        dup = invoices["invoice_id"].duplicated().sum()
        assert dup == 0, f"Có {dup} invoice_id bị trùng — khoá chính phải là duy nhất"


# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║              2. Tính toàn vẹn & Phân phối dữ liệu                          ║
# ╚══════════════════════════════════════════════════════════════════════════════╝


class TestDataDistribution:
    """Kiểm tra số lượng dòng, tỷ lệ nhãn, và phân phối 3 nhóm khách hàng."""

    def test_customer_exact_count(self, customers):
        n = len(customers)
        assert n == _N_CUSTOMERS, (
            f"Cần đúng {_N_CUSTOMERS} khách hàng theo đặc tả, thực tế: {n}"
        )
        log.info("✅ customers: %d dòng (đúng đặc tả)", n)

    def test_invoice_minimum_count(self, invoices):
        n = len(invoices)
        assert n >= _MIN_INVOICES, (
            f"Invoices quá ít: {n:,} < ngưỡng tối thiểu {_MIN_INVOICES:,}"
        )
        log.info("✅ invoices minimum OK: %d dòng", n)

    def test_invoice_target_count_range(self, invoices):
        n = len(invoices)
        low = int(_TARGET_INVOICES * 0.85)
        high = int(_TARGET_INVOICES * 1.30)  # +30% chấp nhận do Q4 boost
        assert low <= n <= high, (
            f"Invoice count {n:,} ngoài khoảng hợp lý [{low:,} – {high:,}] "
            f"(target = {_TARGET_INVOICES:,})"
        )
        log.info("✅ invoices: %d dòng (target ~%d)", n, _TARGET_INVOICES)

    def test_good_payer_ratio(self, customers):
        ratio = (customers["customer_profile"] == "good").mean()
        assert abs(ratio - 0.60) <= _STAT_TOL, (
            f"Good payer = {ratio:.1%}, kỳ vọng 60% ± {_STAT_TOL:.0%}"
        )
        log.info("✅ Good payer ratio: %.1f%%", ratio * 100)

    def test_mixed_payer_ratio(self, customers):
        ratio = (customers["customer_profile"] == "mixed").mean()
        assert abs(ratio - 0.30) <= _STAT_TOL, (
            f"Occasional Late (mixed) = {ratio:.1%}, kỳ vọng 30% ± {_STAT_TOL:.0%}"
        )
        log.info("✅ Mixed payer ratio: %.1f%%", ratio * 100)

    def test_bad_payer_ratio(self, customers):
        ratio = (customers["customer_profile"] == "bad").mean()
        assert abs(ratio - 0.10) <= _STAT_TOL, (
            f"Chronic Late (bad) = {ratio:.1%}, kỳ vọng 10% ± {_STAT_TOL:.0%}"
        )
        log.info("✅ Bad payer ratio: %.1f%%", ratio * 100)

    def test_three_profiles_sum_to_one(self, customers):
        dist = customers["customer_profile"].value_counts(normalize=True)
        total = dist.sum()
        assert abs(total - 1.0) < 1e-9, (
            f"Tổng tỷ lệ 3 nhóm = {total} ≠ 1.0 — có profile không hợp lệ?"
        )

    def test_overdue_label_imbalance_in_range(self, invoices):
        """
        Tỷ lệ nhãn dương 'overdue' đạt ngưỡng ~5% (lý thuyết: 0.3×4% + 0.1×38.5%).
        Dải [3%, 35%]: lower-bound 3% để chứa dao động Poisson + exponential delay.
        """
        ratio = (invoices["payment_status"] == "overdue").mean()
        assert 0.03 <= ratio <= 0.35, (
            f"Overdue (positive label) = {ratio:.1%}, ngoài dải kiểm chứng [3%, 35%]"
        )
        log.info("✅ Overdue label ratio: %.1f%% (Early Warning imbalance check)", ratio * 100)

    def test_all_customers_have_invoices(self, customers, invoices):
        invoiced = set(invoices["customer_id"].unique())
        all_cust = set(customers["customer_id"])
        not_invoiced = all_cust - invoiced
        assert not not_invoiced, (
            f"{len(not_invoiced)} khách hàng không có invoice nào — kiểm tra vòng lặp generate_invoices"
        )

    def test_date_range_covers_all_months(self, invoices):
        # generate_data dùng stride 30 ngày nên 36 iterations → ~34 calendar months
        # (một số tháng xuất hiện 2 lần, ví dụ: Tháng 1 được phủ bởi m=0 và m=1).
        # Kiểm tra số unique year_month strings (≥ N_MONTHS - 3 = 33) thay vì đúng 36.
        unique_ym = invoices["year_month"].nunique()
        assert unique_ym >= _N_MONTHS - 3, (
            f"Chỉ có {unique_ym} year_month khác nhau, cần ít nhất {_N_MONTHS - 3}"
        )
        log.info("✅ Date range: %d unique year_month (stride 30d OK)", unique_ym)

    def test_customer_tier_distribution(self, customers):
        dist = customers["tier"].value_counts(normalize=True)
        # Theo generate_data: Bronze 50%, Silver 30%, Gold 20%
        assert abs(dist.get("Bronze", 0) - 0.50) <= _STAT_TOL, (
            f"Bronze tier = {dist.get('Bronze', 0):.1%}, kỳ vọng 50%"
        )
        assert abs(dist.get("Silver", 0) - 0.30) <= _STAT_TOL, (
            f"Silver tier = {dist.get('Silver', 0):.1%}, kỳ vọng 30%"
        )
        assert abs(dist.get("Gold", 0) - 0.20) <= _STAT_TOL, (
            f"Gold tier = {dist.get('Gold', 0):.1%}, kỳ vọng 20%"
        )
        log.info("✅ Tier distribution OK")

    def test_payment_methods_distribution(self, payment_history):
        dist = payment_history["payment_method"].value_counts(normalize=True)
        # Theo generate_data: Chuyen khoan 75%, Tien mat 15%, Sec 10%
        chuyen_khoan = dist.get("Chuyen khoan", 0)
        assert chuyen_khoan > 0.60, (
            f"Phương thức 'Chuyen khoan' = {chuyen_khoan:.1%}, kỳ vọng ~75%"
        )
        log.info("✅ Payment methods OK — Chuyen khoan: %.1f%%", chuyen_khoan * 100)


# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                3. Tính thực tế ngành (Business Realism)                    ║
# ╚══════════════════════════════════════════════════════════════════════════════╝


class TestBusinessRealism:
    """Kiểm tra tương quan ngành và chu kỳ mùa vụ."""

    @pytest.mark.xfail(
        reason=(
            "generate_data.py gán industry ngẫu nhiên, hoàn toàn độc lập với customer_profile. "
            "Cần bổ sung bảng ánh xạ industry → base_late_prob để test này pass. "
            "Ví dụ: INDUSTRY_LATE_PROB = {'Xay dung': 0.40, 'Cong nghe': 0.08, ...}"
        ),
    )
    def test_construction_highest_avg_overdue(self, invoices_enriched):
        """Ngành Xây dựng phải có avg overdue_days cao nhất — đặc thù dòng tiền ngành."""
        avg_by_industry = (
            invoices_enriched.groupby("industry")["overdue_days"].mean().sort_values(ascending=False)
        )
        log.info("Avg overdue days by industry:\n%s", avg_by_industry.to_string())

        xay_dung_val = avg_by_industry.get("Xay dung", -1)
        assert xay_dung_val >= 0, "Không tìm thấy ngành 'Xay dung' trong dữ liệu"
        assert xay_dung_val == avg_by_industry.iloc[0], (
            f"Xây dựng ({xay_dung_val:.1f}d) không phải cao nhất — "
            f"ngành cao nhất thực tế: {avg_by_industry.index[0]} ({avg_by_industry.iloc[0]:.1f}d)"
        )

    @pytest.mark.xfail(
        reason=(
            "generate_data.py gán industry ngẫu nhiên, hoàn toàn độc lập với customer_profile. "
            "Cần bổ sung bảng ánh xạ industry → base_late_prob để test này pass."
        ),
    )
    def test_tech_lowest_avg_overdue(self, invoices_enriched):
        """Ngành Công nghệ phải có avg overdue_days thấp nhất — chỉ số thanh toán tốt nhất."""
        avg_by_industry = (
            invoices_enriched.groupby("industry")["overdue_days"].mean().sort_values()
        )
        log.info("Avg overdue days by industry (sorted asc):\n%s", avg_by_industry.to_string())

        cong_nghe_val = avg_by_industry.get("Cong nghe", float("inf"))
        assert cong_nghe_val < float("inf"), "Không tìm thấy ngành 'Cong nghe' trong dữ liệu"
        assert cong_nghe_val == avg_by_industry.iloc[0], (
            f"Công nghệ ({cong_nghe_val:.1f}d) không phải thấp nhất — "
            f"ngành thấp nhất thực tế: {avg_by_industry.index[0]} ({avg_by_industry.iloc[0]:.1f}d)"
        )

    def test_q4_revenue_uplift_20_to_30_pct(self, invoices):
        """
        Doanh thu Q4 (tháng 10-12) phải cao hơn ~25% so với iteration không phải Q4.

        Groupby calendar month bị lệch vì stride 30 ngày khiến Jan/May xuất hiện
        2 lần trong cùng 1 calendar month, làm méo trung bình. Cách đúng: tính per
        iteration m (trích từ invoice_id: INV_{cust_id}_{m:03d}_{i:03d}).
        """
        df = invoices.copy()
        # Trích iteration index m từ invoice_id
        df["m"] = df["invoice_id"].str.extract(r"_(\d{3})_\d{3}$").astype(int)
        df["inv_month"] = pd.to_datetime(df["invoice_date"]).dt.month
        df["is_q4"] = df["inv_month"].isin(_Q4_MONTHS)

        # Tổng doanh thu per iteration
        m_stats = df.groupby("m").agg(
            total_rev=("invoice_amount", "sum"),
            is_q4=("is_q4", "first"),
        )
        q4_avg = m_stats[m_stats["is_q4"]]["total_rev"].mean()
        other_avg = m_stats[~m_stats["is_q4"]]["total_rev"].mean()
        ratio = q4_avg / other_avg

        log.info(
            "Q4 per-iteration avg revenue: %,.0f | Other: %,.0f | Ratio: %.3f",
            q4_avg, other_avg, ratio,
        )
        assert 1.10 <= ratio <= 1.45, (
            f"Q4/other per-iteration revenue ratio = {ratio:.2f}, "
            f"kỳ vọng 1.15–1.35 (season_mult=1.25 → ~1.25)"
        )
        log.info("✅ Q4 seasonality OK — cao hơn %.1f%% so với non-Q4", (ratio - 1) * 100)

    def test_q4_invoice_volume_uplift(self, invoices):
        """Số invoice per iteration trong Q4 phải cao hơn non-Q4 (season_mult=1.25)."""
        df = invoices.copy()
        df["m"] = df["invoice_id"].str.extract(r"_(\d{3})_\d{3}$").astype(int)
        df["inv_month"] = pd.to_datetime(df["invoice_date"]).dt.month
        df["is_q4"] = df["inv_month"].isin(_Q4_MONTHS)

        m_stats = df.groupby("m").agg(
            count=("invoice_id", "count"),
            is_q4=("is_q4", "first"),
        )
        q4_avg = m_stats[m_stats["is_q4"]]["count"].mean()
        other_avg = m_stats[~m_stats["is_q4"]]["count"].mean()
        ratio = q4_avg / other_avg

        assert ratio > 1.10, (
            f"Q4 invoice volume ratio = {ratio:.2f}x per iteration, kỳ vọng > 1.10x"
        )
        log.info("✅ Q4 volume uplift: %.2fx per iteration vs non-Q4", ratio)

    @pytest.mark.xfail(
        reason=(
            "Hiệu ứng Tết (tháng 1-2 giảm 15-20%) chưa được code trong generate_data.py. "
            "generate_data hiện chỉ có Q4 uplift (season_mult=1.25), không có Tết dip. "
            "Cần thêm: season_mult = 0.82 if month_num in [1, 2] else season_mult"
        ),
    )
    def test_tet_jan_feb_revenue_dip_15_20_pct(self, invoices):
        """Doanh thu tháng 1-2 phải thấp hơn ~15-20% so với baseline tháng 3-9 (hiệu ứng Tết)."""
        df = invoices.copy()
        df["month"] = pd.to_datetime(df["invoice_date"]).dt.month

        monthly_rev = df.groupby("month")["invoice_amount"].sum()
        tet_avg = monthly_rev[monthly_rev.index.isin(_TET_MONTHS)].mean()
        baseline_avg = monthly_rev[monthly_rev.index.isin(_BASELINE_MONTHS)].mean()
        ratio = tet_avg / baseline_avg

        log.info(
            "Tết (Jan-Feb) avg: %,.0f | Baseline (Mar-Sep): %,.0f | Ratio: %.3f",
            tet_avg,
            baseline_avg,
            ratio,
        )
        assert 0.75 <= ratio <= 0.90, (
            f"Tết dip ratio = {ratio:.2f}, kỳ vọng 0.80–0.85 (giảm 15-20%)"
        )

    def test_bad_profile_highest_overdue_rate(self, invoices_enriched):
        """Nhóm 'bad' phải có tỷ lệ overdue cao nhất — kiểm tra tương quan hành vi."""
        overdue_rate = (
            invoices_enriched.assign(
                is_overdue=lambda d: (d["payment_status"] == "overdue").astype(int)
            )
            .groupby("customer_profile")["is_overdue"]
            .mean()
        )
        log.info("Overdue rate by profile:\n%s", overdue_rate.to_string())

        rate_bad = overdue_rate.get("bad", 0)
        rate_mixed = overdue_rate.get("mixed", 0)
        rate_good = overdue_rate.get("good", 1)

        assert rate_bad > rate_mixed, (
            f"Profile 'bad' ({rate_bad:.1%}) phải có overdue rate > 'mixed' ({rate_mixed:.1%})"
        )
        assert rate_mixed > rate_good, (
            f"Profile 'mixed' ({rate_mixed:.1%}) phải có overdue rate > 'good' ({rate_good:.1%})"
        )
        log.info(
            "✅ Overdue rate: bad=%.1f%% > mixed=%.1f%% > good=%.1f%%",
            rate_bad * 100,
            rate_mixed * 100,
            rate_good * 100,
        )

    def test_bad_profile_higher_avg_delay(self, invoices_enriched):
        """Nhóm 'bad' phải có avg overdue_days cao hơn các nhóm còn lại."""
        avg_delay = (
            invoices_enriched[invoices_enriched["overdue_days"] > 0]
            .groupby("customer_profile")["overdue_days"]
            .mean()
        )
        log.info("Avg delay (overdue only) by profile:\n%s", avg_delay.to_string())

        assert avg_delay.get("bad", 0) > avg_delay.get("good", float("inf")), (
            "Profile 'bad' phải có avg delay (overdue invoices) cao hơn 'good'"
        )
        log.info("✅ Avg delay tương quan đúng với payment_profile")

    def test_shock_customers_exist(self, invoices):
        """
        5% KH nhận cu soc (late_prob nhân đôi sau iteration 20-28).
        Phát hiện bằng cách tách early (m < 20) vs late (m >= 20) qua invoice_id,
        dùng is_late = overdue_days > 0 thay vì payment_status=='overdue' vì
        signal mạnh hơn: diff kỳ vọng 5-30% (tùy profile) vs 1-5% với overdue.
        """
        df = invoices.copy()
        # Trích iteration m từ format INV_{cust_id}_{m:03d}_{i:03d}
        df["m"] = df["invoice_id"].str.extract(r"_(\d{3})_\d{3}$").astype(int)
        # Proxy trực tiếp cho is_late trong generate_data (delay > 0 ↔ is_late=True)
        df["is_late"] = df["overdue_days"] > 0

        SHOCK_START_M = 20  # shock_month nằm trong [20, 28)
        early = df[df["m"] < SHOCK_START_M]
        late = df[df["m"] >= SHOCK_START_M]

        early_rate = early.groupby("customer_id")["is_late"].mean()
        late_rate = late.groupby("customer_id")["is_late"].mean()

        common = early_rate.index.intersection(late_rate.index)
        # Ngưỡng 0.025 — safe minimum:
        #   good-shock (worst case, shock_month=27): diff ≈ 0.028 > 0.025
        #   mixed-shock: diff ≈ 0.17-0.30
        #   bad-shock:   diff ≈ 0.11-0.18
        shocked = ((late_rate[common] - early_rate[common]) > 0.025).sum()
        shock_pct = shocked / len(common)

        log.info(
            "KH có dấu hiệu cu soc (is_late shift > 2.5%%): %d / %d (%.1f%%)",
            shocked, len(common), shock_pct * 100,
        )
        # Kỳ vọng ~5% (tất cả profiles × 5% shock probability đều detectable)
        assert shock_pct > 0.01, (
            f"Chỉ phát hiện {shock_pct:.1%} KH bị shock hành vi (ngưỡng 2.5%%), "
            f"kỳ vọng > 1% (~{int(len(common) * 0.05)} KH từ shock_prob=5%%)"
        )


# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                   4. Tính tái lập (Reproducibility)                        ║
# ╚══════════════════════════════════════════════════════════════════════════════╝


class TestReproducibility:
    """Đảm bảo random seed được cố định — 2 lần chạy độc lập cho kết quả trùng khớp 100%."""

    def test_customers_identical_across_runs(self, gen):
        """Chạy generate_customers() hai lần với cùng seed → kết quả phải giống nhau."""
        np.random.seed(gen.SEED)
        run1 = gen.generate_customers()

        np.random.seed(gen.SEED)
        run2 = gen.generate_customers()

        try:
            pd.testing.assert_frame_equal(run1, run2, check_names=True)
        except AssertionError as e:
            pytest.fail(
                f"customers KHÔNG tái lập được sau 2 lần chạy:\n{e}"
            )
        log.info("✅ Reproducibility customers: trùng khớp 100%%")

    def test_invoices_count_identical_across_runs(self, gen):
        """Invoice count phải giống nhau khi reset seed — kiểm tra Poisson sampler."""
        np.random.seed(gen.SEED)
        c1 = gen.generate_customers()
        i1_len = len(gen.generate_invoices(c1))

        np.random.seed(gen.SEED)
        c2 = gen.generate_customers()
        i2_len = len(gen.generate_invoices(c2))

        assert i1_len == i2_len, (
            f"Invoice count không tái lập: lần 1={i1_len:,}, lần 2={i2_len:,}"
        )
        log.info("✅ Invoice count reproducible: %d dòng", i1_len)

    def test_customer_ids_deterministic_across_seeds(self, gen):
        """customer_id là chuỗi format cố định — không phụ thuộc random state."""
        np.random.seed(gen.SEED)
        ids1 = gen.generate_customers()["customer_id"].tolist()

        np.random.seed(gen.SEED + 999)
        ids2 = gen.generate_customers()["customer_id"].tolist()

        assert ids1 == ids2, (
            "customer_id thay đổi theo seed — ID phải là chuỗi format cố định f'CUS_{i:04d}'"
        )
        log.info("✅ customer_id deterministic bất kể seed")

    def test_different_seeds_produce_different_stochastic_columns(self, gen):
        """Xác nhận seed có tác dụng thực sự: seed khác → phân phối cột ngẫu nhiên khác."""
        np.random.seed(gen.SEED)
        df_a = gen.generate_customers()

        np.random.seed(gen.SEED + 1)
        df_b = gen.generate_customers()

        stochastic_cols = ["industry", "tier", "credit_limit", "customer_profile", "region"]
        any_diff = any(not df_a[col].equals(df_b[col]) for col in stochastic_cols)
        assert any_diff, (
            "Seed 42 và Seed 43 cho ra dữ liệu giống hệt nhau trên các cột ngẫu nhiên — "
            "kiểm tra lại cơ chế np.random.seed trong generate_data.py"
        )
        log.info("✅ Seed sensitivity OK: seed khác → data khác")

    def test_seed_constant_is_defined(self, gen):
        """SEED phải được khai báo tường minh trong module."""
        assert hasattr(gen, "SEED"), "generate_data.py thiếu hằng SEED"
        assert isinstance(gen.SEED, int), f"SEED phải là int, thực tế: {type(gen.SEED)}"
        log.info("✅ SEED = %d (int, tường minh)", gen.SEED)


# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                    Standalone runner (python tests/...)                    ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

if __name__ == "__main__":
    import subprocess

    print("=" * 60)
    print("DATA GENERATION LAYER — TEST SUITE")
    print("=" * 60)
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            __file__,
            "-v",
            "--tb=short",
            "--no-header",
        ],
        cwd=str(ROOT),
    )
    print("=" * 60)
    if result.returncode == 0:
        print("✅ TẤT CẢ TESTS PASS — Data Generation Layer sạch")
    else:
        print("❌ CÓ TESTS FAIL — Xem chi tiết ở trên")
    print("=" * 60)
    sys.exit(result.returncode)

"""
Sinh du lieu mo phong cho he thong FIAM.
Output: data/raw/customers.parquet, data/raw/invoices.parquet
        data/raw/payment_history.parquet
Target: ~360,000 dong invoices (500 KH x 36 thang x ~20 hoa don)
"""
import pandas as pd
import numpy as np
from pathlib import Path
from datetime import date, timedelta

# ── Cau hinh ──────────────────────────────────────────────────────
SEED             = 42
N_CUSTOMERS      = 500
N_MONTHS         = 36
AVG_INVOICES     = 20
START_DATE       = date(2022, 1, 1)

INDUSTRIES = ["San xuat", "Ban le", "Dich vu", "Xay dung", "Cong nghe"]
REGIONS    = ["Ha Noi", "HCM", "Da Nang", "Khac"]
TIERS      = ["Gold", "Silver", "Bronze"]

# 3 ho so hanh vi thanh toan
PROFILES = {
    "good":  {"weight": 0.60, "late_prob": 0.05, "avg_delay": 3,  "shock_prob": 0.01},
    "mixed": {"weight": 0.30, "late_prob": 0.30, "avg_delay": 15, "shock_prob": 0.03},
    "bad":   {"weight": 0.10, "late_prob": 0.75, "avg_delay": 45, "shock_prob": 0.08},
}

np.random.seed(SEED)


# ── 1. Customers ──────────────────────────────────────────────────
def generate_customers() -> pd.DataFrame:
    n = N_CUSTOMERS
    profile_keys    = list(PROFILES.keys())
    profile_weights = [v["weight"] for v in PROFILES.values()]

    return pd.DataFrame({
        "customer_id":        [f"CUS_{i:04d}" for i in range(n)],
        "customer_name":      [f"Cong ty TNHH {i:04d}" for i in range(n)],
        "industry":           np.random.choice(INDUSTRIES, n),
        "tier":               np.random.choice(TIERS, n, p=[0.20, 0.30, 0.50]),
        "credit_limit":       np.random.randint(50, 500, n) * 1_000_000,
        "payment_terms_day":  np.random.choice([15, 30, 45, 60], n),
        "region":             np.random.choice(REGIONS, n),
        "customer_since":     [
            (START_DATE - timedelta(days=int(d))).isoformat()
            for d in np.random.randint(0, 730, n)
        ],
        "customer_profile":   np.random.choice(profile_keys, n, p=profile_weights),
        "assigned_collector": np.random.choice(
            ["Nguyen A", "Tran B", "Le C", "Pham D"], n
        ),
    })


# ── 2. Invoices ───────────────────────────────────────────────────
def generate_invoices(customers: pd.DataFrame) -> pd.DataFrame:
    rows = []

    for _, cust in customers.iterrows():
        prof      = PROFILES[cust["customer_profile"]]
        terms_day = int(cust["payment_terms_day"])

        # Cu soc ngau nhien: 5% KH thay doi hanh vi dot ngot o thang 20-28
        shock_month = (
            np.random.randint(20, 28)
            if np.random.random() < 0.05 else None
        )

        for m in range(N_MONTHS):
            inv_date   = START_DATE + timedelta(days=m * 30)
            month_num  = inv_date.month

            # Seasonality Q4 +25%
            season_mult = 1.25 if month_num in [10, 11, 12] else 1.0
            n_inv = max(1, int(np.random.poisson(AVG_INVOICES * season_mult)))

            # Sau cu soc -> late_prob tang gap doi
            late_prob = prof["late_prob"]
            if shock_month and m >= shock_month:
                late_prob = min(late_prob * 2, 0.95)

            for i in range(n_inv):
                amount   = int(np.random.randint(5, 200) * 1_000_000)
                due_date = inv_date + timedelta(days=terms_day)
                is_late  = np.random.random() < late_prob

                if is_late:
                    delay      = max(1, int(np.random.exponential(prof["avg_delay"])))
                    status     = "overdue" if delay > 30 else "paid"
                    paid_date  = (due_date + timedelta(days=delay)).isoformat()
                    paid_amt   = amount
                else:
                    delay      = -int(np.random.randint(0, 5))
                    status     = "paid"
                    paid_date  = (due_date + timedelta(days=delay)).isoformat()
                    paid_amt   = amount

                rows.append({
                    "invoice_id":      f"INV_{cust['customer_id']}_{m:03d}_{i:03d}",
                    "customer_id":     cust["customer_id"],
                    "invoice_date":    inv_date.isoformat(),
                    "due_date":        due_date.isoformat(),
                    "invoice_amount":  amount,
                    "payment_status":  status,
                    "paid_amount":     paid_amt,
                    "paid_date":       paid_date,
                    "overdue_days":    max(0, delay),  # days past due; early payments = 0 not negative
                    "invoice_type":    np.random.choice(
                        ["dich vu", "san pham", "tu van"],
                        p=[0.5, 0.3, 0.2]
                    ),
                    "year_month":      inv_date.strftime("%Y-%m"),
                })

    return pd.DataFrame(rows)


# ── 3. Payment history ─────────────────────────────────────────────
def generate_payment_history(invoices: pd.DataFrame) -> pd.DataFrame:
    paid = invoices[invoices["payment_status"] == "paid"].copy()
    paid = paid.rename(columns={
        "paid_amount": "amount_paid",
        "paid_date":   "payment_date",
    })
    paid["payment_method"] = np.random.choice(
        ["Chuyen khoan", "Tien mat", "Sec"],
        size=len(paid), p=[0.75, 0.15, 0.10]
    )
    paid["payment_ref"] = [f"PAY_{i:07d}" for i in range(len(paid))]
    return paid[[
        "invoice_id", "customer_id", "payment_date",
        "amount_paid", "payment_method", "payment_ref"
    ]]


# ── Main ──────────────────────────────────────────────────────────
if __name__ == "__main__":
    out = Path("data/raw")
    out.mkdir(parents=True, exist_ok=True)

    print("Generating customers...")
    customers = generate_customers()
    customers.to_parquet(out / "customers.parquet", index=False)
    print(f"   {len(customers):,} customers")

    print("Generating invoices (~2 min)...")
    invoices = generate_invoices(customers)
    invoices.to_parquet(out / "invoices.parquet", index=False)
    print(f"   {len(invoices):,} invoices")

    print("Generating payment history...")
    payments = generate_payment_history(invoices)
    payments.to_parquet(out / "payment_history.parquet", index=False)
    print(f"   {len(payments):,} payment records")

    # ── Validation nhanh ─────────────────────────────────────────
    assert len(invoices) >= 300_000, f"Too few rows: {len(invoices)}"
    null_cid = invoices["customer_id"].isna().sum()
    assert null_cid == 0, f"Null customer_id: {null_cid}"
    neg_amt  = (invoices["invoice_amount"] <= 0).sum()
    assert neg_amt == 0, f"Non-positive amount: {neg_amt}"

    print("\nSummary:")
    print(f"   Invoices total : {len(invoices):,}")
    print(f"   Date range     : {invoices['invoice_date'].min()} -> {invoices['invoice_date'].max()}")
    print(f"   Overdue ratio  : {(invoices['payment_status']=='overdue').mean():.1%}")
    print(f"   Unique KH      : {invoices['customer_id'].nunique():,}")
    print("\nData generation complete!")

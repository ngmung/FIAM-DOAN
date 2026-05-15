"""
Build tenant mart directly from uploaded Excel raw parquet files.

Inputs (per-tenant):
- data/companies/<company_id>/raw/ban_hang.parquet
- data/companies/<company_id>/raw/thu_tien_gui.parquet  (optional)
- data/companies/<company_id>/raw/thu_tien_mat.parquet  (optional)
- data/companies/<company_id>/raw/khach_hang.parquet    (optional)

Output:
- data/companies/<company_id>/marts/risk_dashboard_table.csv
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.company_paths import get_marts_dir, get_raw_dir


def _norm_name(s: pd.Series) -> pd.Series:
    return (
        s.fillna("")
        .astype(str)
        .str.replace(r"\s+", " ", regex=True)
        .str.strip()
        .str.upper()
    )


def _to_float(s: pd.Series) -> pd.Series:
    return pd.to_numeric(
        s.fillna("")
        .astype(str)
        .str.replace(",", "", regex=False)
        .str.replace(" ", "", regex=False),
        errors="coerce",
    ).fillna(0.0)


def _to_month(s: pd.Series) -> pd.Series:
    dt = pd.to_datetime(s, errors="coerce")
    return dt.dt.to_period("M").astype(str)


def _load_master_name_to_id(raw_dir: Path) -> dict[str, str]:
    p = raw_dir / "khach_hang.parquet"
    if not p.exists():
        return {}
    try:
        df = pd.read_parquet(p)
    except Exception:
        return {}
    if "Tên khách hàng" not in df.columns:
        return {}
    ids = (
        df["Mã khách hàng"].astype(str).str.strip()
        if "Mã khách hàng" in df.columns
        else pd.Series([""] * len(df), index=df.index)
    )
    names = _norm_name(df["Tên khách hàng"])
    out: dict[str, str] = {}
    for n, cid in zip(names.tolist(), ids.tolist()):
        if not n:
            continue
        cid = str(cid or "").strip()
        if cid:
            out[n] = cid
    return out


def build_mart_df(raw_dir: Path) -> pd.DataFrame:
    sales_p = raw_dir / "ban_hang.parquet"
    bank_p = raw_dir / "thu_tien_gui.parquet"
    cash_p = raw_dir / "thu_tien_mat.parquet"
    if not sales_p.exists():
        raise FileNotFoundError(f"Missing {sales_p}")

    sales = pd.read_parquet(sales_p)
    sale_date_col = "Ngày hạch toán" if "Ngày hạch toán" in sales.columns else "Ngày hóa đơn"
    if "Khách hàng" not in sales.columns or sale_date_col not in sales.columns:
        raise ValueError("ban_hang.parquet thiếu cột bắt buộc")
    sales_name = _norm_name(sales["Khách hàng"])
    sales_month = _to_month(sales[sale_date_col])
    sales_amt_col = (
        "Tổng tiền thanh toán"
        if "Tổng tiền thanh toán" in sales.columns
        else ("Giá trị hóa đơn" if "Giá trị hóa đơn" in sales.columns else "Thành tiền")
    )
    if sales_amt_col not in sales.columns:
        raise ValueError("ban_hang.parquet thiếu cột tiền bán")
    sales_amt = _to_float(sales[sales_amt_col])
    sales_df = pd.DataFrame(
        {"customer_name_std": sales_name, "month": sales_month, "total_sales": sales_amt}
    )
    sales_df = sales_df[(sales_df["customer_name_std"] != "") & (sales_df["month"] != "NaT")]
    sales_agg = (
        sales_df.groupby(["customer_name_std", "month"], as_index=False)["total_sales"].sum()
    )

    pay_frames: list[pd.DataFrame] = []
    for p in (bank_p, cash_p):
        if not p.exists():
            continue
        df = pd.read_parquet(p)
        if "Đối tượng" not in df.columns or "Ngày hạch toán" not in df.columns or "Số tiền" not in df.columns:
            continue
        pay_frames.append(
            pd.DataFrame(
                {
                    "customer_name_std": _norm_name(df["Đối tượng"]),
                    "month": _to_month(df["Ngày hạch toán"]),
                    "total_payment": _to_float(df["Số tiền"]),
                }
            )
        )
    if pay_frames:
        pay_df = pd.concat(pay_frames, ignore_index=True)
        pay_df = pay_df[(pay_df["customer_name_std"] != "") & (pay_df["month"] != "NaT")]
        pay_agg = pay_df.groupby(["customer_name_std", "month"], as_index=False)["total_payment"].sum()
    else:
        pay_agg = pd.DataFrame(columns=["customer_name_std", "month", "total_payment"])

    out = sales_agg.merge(pay_agg, on=["customer_name_std", "month"], how="outer")
    out["total_sales"] = pd.to_numeric(out["total_sales"], errors="coerce").fillna(0.0)
    out["total_payment"] = pd.to_numeric(out["total_payment"], errors="coerce").fillna(0.0)
    out = out.sort_values(["customer_name_std", "month"]).reset_index(drop=True)

    out["cum_sales"] = out.groupby("customer_name_std")["total_sales"].cumsum()
    out["cum_payment"] = out.groupby("customer_name_std")["total_payment"].cumsum()
    out["collection_gap"] = (out["cum_sales"] - out["cum_payment"]).clip(lower=0.0)

    den = out["cum_sales"].replace(0, np.nan)
    out["risk_probability"] = (out["collection_gap"] / den).fillna(0.0).clip(0.0, 1.0)
    out["risk_score_100"] = (out["risk_probability"] * 100.0).round(2)
    out["risk_level"] = np.select(
        [out["risk_score_100"] >= 70, out["risk_score_100"] >= 40],
        ["HIGH", "MEDIUM"],
        default="LOW",
    )
    out["is_risky"] = (out["risk_score_100"] >= 70).astype(int)

    # Snapshot date = end of month
    m = pd.to_datetime(out["month"] + "-01", errors="coerce")
    out["snapshot_date"] = (m + pd.offsets.MonthEnd(0)).dt.strftime("%Y-%m-%d")

    name_to_id = _load_master_name_to_id(raw_dir)
    out["customer_name"] = out["customer_name_std"].str.title()
    out["customer_id"] = out["customer_name_std"].map(name_to_id)
    miss = out["customer_id"].isna()
    out.loc[miss, "customer_id"] = (
        "CUS_"
        + out.loc[miss, "customer_name_std"]
        .str.replace(r"[^A-Z0-9]+", "", regex=True)
        .str.slice(0, 12)
    )
    out["customer_id"] = out["customer_id"].astype(str)

    keep = [
        "customer_id",
        "customer_name",
        "customer_name_std",
        "month",
        "snapshot_date",
        "total_sales",
        "total_payment",
        "collection_gap",
        "risk_probability",
        "risk_score_100",
        "risk_level",
        "is_risky",
    ]
    return out[keep]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--company-id", required=True)
    args = parser.parse_args()
    company_id = str(args.company_id).strip()
    raw_dir = get_raw_dir(company_id)

    if not raw_dir.is_dir():
        print(
            f"ERROR: Thư mục raw của công ty chưa tồn tại: {raw_dir}\n"
            f"Hãy upload file Excel và chạy excel_to_raw.py --company-id {company_id} trước.",
            file=sys.stderr,
        )
        sys.exit(1)

    df = build_mart_df(raw_dir)
    marts_dir = get_marts_dir(company_id)
    marts_dir.mkdir(parents=True, exist_ok=True)
    out = marts_dir / "risk_dashboard_table.csv"
    df.to_csv(out, index=False, encoding="utf-8-sig")
    print(f"Saved mart: {out}")
    print(f"Rows: {len(df):,} | Customers: {df['customer_id'].nunique():,}")


if __name__ == "__main__":
    main()

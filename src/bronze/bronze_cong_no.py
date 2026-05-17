
"""
Bronze layer cho bảng công nợ phải thu.
Phiên bản PANDAS-ONLY do Python 3.13 chưa tương thích PySpark khi write.

[FIX v2] Cải thiện filter: loại dòng "Cộng nhóm: <<Khác>>", TÁCH RIÊNG KH vs NCC,
         loại text rác, chỉ giữ customer_code format đúng (KH/CN + số).
[FIX v3] Multi-tenant support: --company-id, COLUMN_MAP bỏ hardcode tên công ty.
[FIX v4] Dual-schema support:
- _detect_format()  : nhận diện tự động "tuoi_no" vs "chitiet" từ column names / cell values.
- _parse_tuoi_no()  : refactor logic tuổi nợ vào function riêng — logic không đổi.
- _parse_chitiet()  : parser mới cho "Chi tiết công nợ phải thu khách hàng":
    • customer_name  : ffill theo boundary của mỗi block khách hàng.
    • total_debt     : ưu tiên dòng "Số dư cuối kỳ", fallback running balance cuối, fallback 0.
    • customer_code  : stable MD5 hash (file không có mã KH format chuẩn KH/NCC).
    • entity_type    : "customer" cố định (phải thu không chứa NCC).
    • aging buckets  : 0.0 — gold_aging_features không dùng các cột này.
- _normalize_output(): đảm bảo output schema giống nhau từ cả 2 parser.
- snapshot_date     : thống nhất pd.Timestamp.today().normalize() cho cả 2 format.
"""
import argparse
import hashlib
import os
import re
import shutil
import sys
from pathlib import Path

import pandas as pd

LEGACY_RAW_PATH = "data/raw/phan_tich_cong_no_phai_thu_theo_tuoi_no.parquet"
LEGACY_OUT_DIR = "data/bronze/bronze_cong_no"

# ─── Tuoi_no (aging pivot) constants ─────────────────────────────────────────
# Cột đầu tiên là tên công ty (khác nhau mỗi tenant) — rename theo position tại runtime.
COLUMN_MAP = {
    "Unnamed: 1": "customer_name",
    "Unnamed: 3": "address",
    "Unnamed: 5": "total_debt",
    "Unnamed: 7": "no_due_date_debt",
    "Unnamed: 8": "before_due_0_30",
    "Unnamed: 9": "before_due_31_60",
    "Unnamed: 10": "before_due_61_90",
    "Unnamed: 11": "before_due_91_120",
    "Unnamed: 12": "before_due_over_120",
    "Unnamed: 13": "before_due_total",
    "Unnamed: 15": "overdue_1_30",
    "Unnamed: 16": "overdue_31_60",
    "Unnamed: 17": "overdue_61_90",
    "Unnamed: 18": "overdue_91_120",
    "Unnamed: 19": "overdue_over_120",
    "Unnamed: 20": "overdue_total",
}

NUMERIC_COLS = [
    "total_debt", "no_due_date_debt",
    "before_due_0_30", "before_due_31_60", "before_due_61_90",
    "before_due_91_120", "before_due_over_120", "before_due_total",
    "overdue_1_30", "overdue_31_60", "overdue_61_90",
    "overdue_91_120", "overdue_over_120", "overdue_total",
]

VALID_CODE_PATTERN = re.compile(r"^(KH|NCC|CN)\d+$", re.IGNORECASE)

# ─── Shared output schema ─────────────────────────────────────────────────────
OUTPUT_COLS = [
    "customer_code", "customer_name", "customer_name_std", "address",
    "entity_type", "snapshot_date",
    "total_debt", "no_due_date_debt",
    "before_due_0_30", "before_due_31_60", "before_due_61_90",
    "before_due_91_120", "before_due_over_120", "before_due_total",
    "overdue_1_30", "overdue_31_60", "overdue_61_90",
    "overdue_91_120", "overdue_over_120", "overdue_total",
]

# ─── Chi tiết constants ───────────────────────────────────────────────────────
_CHITIET_LABEL_MAP: dict[str, str] = {
    "Tên khách hàng": "customer_name",
    "Ngày hạch toán": "ngay_hach_toan",
    "Ngày chứng từ":  "ngay_chung_tu",
    "Số chứng từ":    "so_chung_tu",
    "Ngày hóa đơn":   "ngay_hoa_don",
    "Số hóa đơn":     "so_hoa_don",
    "Diễn giải":      "dien_giai",
    "TK công nợ":     "tk_cong_no",
    "TK đối ứng":     "tk_doi_ung",
}

_SUMMARY_RE = re.compile(r"^(CỘNG|TỔNG\s*CỘNG)$", re.IGNORECASE)
# Variant-B group-header pattern: "Tên khách hàng: COMPANY NAME"
_CHITIET_B_GRP_RE = re.compile(r"^Tên khách hàng:\s*", re.IGNORECASE)


# ─── Path resolution ──────────────────────────────────────────────────────────

def _resolve_paths(company_id: str | None) -> tuple[str, str]:
    if not company_id:
        return LEGACY_RAW_PATH, LEGACY_OUT_DIR
    try:
        _root = Path(__file__).resolve().parents[2]
        if str(_root) not in sys.path:
            sys.path.insert(0, str(_root))
        from app.company_paths import get_bronze_dir, get_raw_dir
        return (
            str(get_raw_dir(company_id) / "phan_tich_cong_no_phai_thu_theo_tuoi_no.parquet"),
            str(get_bronze_dir(company_id) / "bronze_cong_no"),
        )
    except ImportError:
        _root = Path(__file__).resolve().parents[2]
        base = _root / "data" / "companies" / company_id
        return (
            str(base / "raw" / "phan_tich_cong_no_phai_thu_theo_tuoi_no.parquet"),
            str(base / "bronze" / "bronze_cong_no"),
        )


# ─── Format detection ─────────────────────────────────────────────────────────

def _detect_format(df: pd.DataFrame) -> str:
    """Return 'tuoi_no' or 'chitiet'.

    Title check first: tuoi_no exports carry the MISA report title as col-0 name.
    Without the title guard, the internal header row inside a tuoi_no file
    (which contains "Tên khách hàng") would incorrectly trigger chitiet.
    """
    if "PHÂN TÍCH CÔNG NỢ" in str(df.columns[0]).upper():
        return "tuoi_no"
    if any("Tên khách hàng" in str(c) for c in df.columns):
        return "chitiet"
    for val in df.iloc[:min(10, len(df))].values.flatten():
        if "Tên khách hàng" in str(val):
            return "chitiet"
    return "tuoi_no"


def _find_header_row(df: pd.DataFrame) -> int | None:
    """Scan row values for 'Tên khách hàng'. Returns row index or None."""
    for i in range(min(15, len(df))):
        for val in df.iloc[i]:
            if "Tên khách hàng" in str(val):
                return i
    return None


# ─── Chi tiết header flattening ───────────────────────────────────────────────

def _build_columns(header_vals: list, subheader_vals: list) -> list[str]:
    """Flatten 2-row MISA header into single-level column names.

    Main row:  [..., "Phát sinh", NaN,  "Số dư", NaN ]
    Sub row:   [..., "Nợ",        "Có", "Nợ",    "Có"]
    Output:    [..., phat_sinh_no, phat_sinh_co, so_du_no, so_du_co]
    """
    def _clean(v) -> str:
        s = str(v).strip()
        if s in ("nan", "<NA>", "None", "") or re.match(r"^Unnamed:\s*\d+$", s):
            return ""
        return s

    cols: list[str] = []
    last_parent = ""
    for i, (h, s) in enumerate(zip(header_vals, subheader_vals)):
        h_str = _clean(h)
        s_str = _clean(s)

        if h_str:
            last_parent = h_str

        if s_str in ("Nợ", "Có"):
            if "Phát sinh" in last_parent:
                cols.append("phat_sinh_no" if s_str == "Nợ" else "phat_sinh_co")
            elif "Số dư" in last_parent:
                cols.append("so_du_no" if s_str == "Nợ" else "so_du_co")
            else:
                safe = re.sub(r"\s+", "_", last_parent.lower())
                cols.append(f"{safe}_{'no' if s_str == 'Nợ' else 'co'}")
        else:
            renamed = _CHITIET_LABEL_MAP.get(h_str)
            if renamed:
                cols.append(renamed)
            elif h_str:
                cols.append(re.sub(r"\s+", "_", h_str.lower()))
            else:
                cols.append(f"_col{i}")

    return cols


# ─── Chi tiết helpers ─────────────────────────────────────────────────────────

def _is_summary_name(name: str) -> bool:
    s = name.strip().upper()
    return not s or bool(_SUMMARY_RE.match(s)) or s.startswith("CỘNG")


def _extract_total_debt(group: pd.DataFrame) -> float:
    """Extract closing balance (total_debt) for one customer group.

    Priority:
      1. Row where dien_giai contains 'Số dư cuối kỳ' → so_du_no value.
      2. Last non-null so_du_no (running balance).
      3. 0.0
    """
    if "dien_giai" in group.columns and "so_du_no" in group.columns:
        closing = group[
            group["dien_giai"].str.contains("Số dư cuối kỳ", case=False, na=False)
        ]
        if not closing.empty:
            val = pd.to_numeric(closing["so_du_no"].iloc[-1], errors="coerce")
            if pd.notna(val):
                return float(val)

    if "so_du_no" in group.columns:
        so_du = pd.to_numeric(group["so_du_no"], errors="coerce").dropna()
        if not so_du.empty:
            return float(so_du.iloc[-1])

    return 0.0


# ─── Parsers ──────────────────────────────────────────────────────────────────

def _parse_tuoi_no(df: pd.DataFrame, snapshot_date: pd.Timestamp) -> pd.DataFrame:
    """Parse MISA aging pivot (tuổi nợ) format.

    Logic is identical to the original main() implementation — refactored to a
    standalone function to allow format dispatch. No behavioral changes except
    snapshot_date now uses today() instead of hardcoded 2025-12-31.
    """
    df = df.iloc[5:].reset_index(drop=True)
    df = df.rename(columns={df.columns[0]: "customer_code"})
    df = df.rename(columns=COLUMN_MAP)
    df = df[["customer_code"] + list(COLUMN_MAP.values())]

    df = df[df["customer_code"].notna()].copy()
    df["customer_code"] = df["customer_code"].astype(str).str.strip()
    df = df[df["customer_code"] != ""]

    n_before = len(df)
    print(f"[INFO] Rows after basic filter: {n_before}")

    valid_mask = df["customer_code"].apply(lambda x: bool(VALID_CODE_PATTERN.match(x)))
    n_invalid = (~valid_mask).sum()
    print(f"[INFO] Loại {n_invalid} dòng có mã không hợp lệ:")
    print(df.loc[~valid_mask, "customer_code"].head(15).tolist())
    df = df[valid_mask].copy()

    df["entity_type"] = df["customer_code"].apply(
        lambda x: "customer" if x.upper().startswith("KH") else "supplier"
    )

    for col in NUMERIC_COLS:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0).astype("float64")

    df["customer_name"] = df["customer_name"].astype(str).str.strip()
    df["address"] = df["address"].astype(str).str.strip()
    df["customer_name_std"] = (
        df["customer_name"]
        .str.replace(r"\s+", " ", regex=True)
        .str.strip()
        .str.upper()
    )
    df = df[df["customer_name_std"].notna()]
    df = df[df["customer_name_std"] != ""]
    df = df[df["customer_name_std"] != "NAN"]

    df["snapshot_date"] = snapshot_date.date()
    return df


def _parse_chitiet_b(df_raw: pd.DataFrame, snapshot_date: pd.Timestamp) -> pd.DataFrame:
    """Parse MISA 'Chi tiết công nợ phải thu' — variant B (skiprows=7).

    Structure:
    - Named columns: 'Ngày hạch toán', 'Diễn giải', ..., 'Số dư', 'Unnamed: 11'
    - Row 0: sub-header (Nợ/Có labels) — skipped.
    - Group headers: col 0 = "Tên khách hàng: CUSTOMER_NAME"
    - Per-customer closing balance: 'Cộng' row → 'Số dư' column (Nợ side).
    - Grand-total 'Cộng' row identified by missing 'TK công nợ' — dropped.
    """
    COL_DATE = df_raw.columns[0]   # "Ngày hạch toán" — also holds group headers
    COL_DG   = "Diễn giải"
    COL_NO   = "Số dư"             # Nợ (receivable) balance
    COL_TK   = "TK công nợ"        # "131" for real rows; NaN for grand-total row

    # Skip sub-header row (row 0: Nợ/Có labels for Phát sinh / Số dư)
    data = df_raw.iloc[1:].copy().reset_index(drop=True)

    # Identify group-header rows
    is_grp = data[COL_DATE].astype(str).apply(lambda v: bool(_CHITIET_B_GRP_RE.match(v)))

    # Extract and forward-fill customer name from group-header rows
    data["_cust_raw"] = data[COL_DATE].where(is_grp, other=None)
    data["_cust_raw"] = data["_cust_raw"].apply(
        lambda v: _CHITIET_B_GRP_RE.sub("", str(v)).strip() if pd.notna(v) else None
    )
    data["_cust_raw"] = data["_cust_raw"].ffill()

    # Remove group-header rows (they carry no numeric data)
    data = data[~is_grp].copy()

    # Drop the grand-total 'Cộng' row: it has no TK công nợ value.
    # Per-customer rows always have TK công nợ = "131".
    if COL_TK in data.columns:
        tk_present = data[COL_TK].astype(str).str.strip().apply(
            lambda v: v not in ("", "nan", "<NA>", "None")
        )
        data = data[tk_present].copy()

    # Drop rows with no assigned customer
    data = data[
        data["_cust_raw"].notna() &
        data["_cust_raw"].astype(str).str.strip().ne("")
    ].copy()

    # Normalised key
    data["_cust_std"] = (
        data["_cust_raw"].astype(str)
        .str.replace(r"\s+", " ", regex=True)
        .str.strip()
        .str.upper()
    )

    # Numeric Nợ balance
    data["_no_val"] = pd.to_numeric(data[COL_NO], errors="coerce").fillna(0.0)

    # Extract total_debt per customer from the 'Cộng' row
    debt: dict[str, float] = {}
    for cust_std, grp in data.groupby("_cust_std", sort=False):
        cong = grp[grp[COL_DG].astype(str).str.strip().str.lower() == "cộng"]
        if not cong.empty:
            debt[str(cust_std)] = float(cong["_no_val"].iloc[-1])
        else:
            # Fallback: last non-zero Nợ balance in the group
            nonzero = grp["_no_val"][grp["_no_val"] > 0]
            debt[str(cust_std)] = float(nonzero.iloc[-1]) if not nonzero.empty else 0.0

    # One row per customer
    df_out = (
        data.drop_duplicates(subset=["_cust_std"])
        [["_cust_raw", "_cust_std"]]
        .rename(columns={"_cust_raw": "customer_name"})
        .copy()
        .reset_index(drop=True)
    )
    df_out["total_debt"] = df_out["_cust_std"].map(debt).fillna(0.0)

    print(f"[INFO] Chi tiết B: {len(df_out)} customers extracted")
    print(f"[INFO] Total debt sum: {df_out['total_debt'].sum():,.0f}")

    def _make_code(name: str) -> str:
        h = hashlib.md5(name.strip().upper().encode("utf-8")).hexdigest()[:8].upper()
        return f"KH_{h}"

    df_out["customer_code"] = df_out["customer_name"].apply(_make_code)
    df_out["entity_type"] = "customer"
    df_out["snapshot_date"] = snapshot_date.date()
    df_out["customer_name_std"] = df_out["_cust_std"]
    df_out = df_out.drop(columns=["_cust_std"])
    df_out["address"] = ""

    for col in [
        "no_due_date_debt",
        "before_due_0_30", "before_due_31_60", "before_due_61_90",
        "before_due_91_120", "before_due_over_120", "before_due_total",
        "overdue_1_30", "overdue_31_60", "overdue_61_90",
        "overdue_91_120", "overdue_over_120", "overdue_total",
    ]:
        df_out[col] = 0.0

    return df_out


def _parse_chitiet(df_raw: pd.DataFrame, snapshot_date: pd.Timestamp) -> pd.DataFrame:
    """Parse MISA 'Chi tiết công nợ phải thu khách hàng' format.

    Dispatches to sub-variant:
      Variant B: col 0 has 'Tên khách hàng: NAME' group-header rows (skiprows=7).
      Variant A: 'Tên khách hàng' appears as a column name or in row values (skiprows=0).
    """
    # ── Variant B: named columns, group headers carry customer name ─────────
    if df_raw.iloc[:min(20, len(df_raw)), 0].astype(str).apply(
        lambda v: bool(_CHITIET_B_GRP_RE.match(v))
    ).any():
        return _parse_chitiet_b(df_raw, snapshot_date)

    # ── Variant A (original logic) ──────────────────────────────────────────
    # ── 1. Locate main header and sub-header ──────────────────────────────
    if any("Tên khách hàng" in str(c) for c in df_raw.columns):
        header_vals = list(df_raw.columns)
        subheader_vals = df_raw.iloc[0].tolist() if len(df_raw) > 0 else [""] * len(header_vals)
        data = df_raw.iloc[1:].reset_index(drop=True)
    else:
        hdr_idx = _find_header_row(df_raw)
        if hdr_idx is None:
            raise ValueError(
                "Không tìm thấy dòng 'Tên khách hàng' trong file chi tiết công nợ."
            )
        header_vals = df_raw.iloc[hdr_idx].tolist()
        subheader_vals = (
            df_raw.iloc[hdr_idx + 1].tolist()
            if hdr_idx + 1 < len(df_raw) else [""] * len(header_vals)
        )
        data = df_raw.iloc[hdr_idx + 2:].reset_index(drop=True)

    # ── 2. Flatten 2-level header → single-level columns ─────────────────
    data = data.copy()
    data.columns = _build_columns(header_vals, subheader_vals)
    data = data.dropna(how="all").reset_index(drop=True)

    if "customer_name" not in data.columns:
        raise ValueError(
            "Không build được cột 'customer_name'. "
            f"Columns detected: {list(data.columns)}"
        )

    # ── 3. Normalize and forward-fill customer_name ───────────────────────
    data["customer_name"] = (
        data["customer_name"]
        .astype(str)
        .str.strip()
        .replace({"nan": "", "<NA>": "", "None": ""})
    )
    # Propagate only real (non-empty, non-summary) names downward.
    # This correctly handles MISA exports where the customer name also
    # appears on the "Số dư cuối kỳ" closing row — those repetitions must
    # NOT create a new group; they are part of the same customer block.
    _mask_real = data["customer_name"].apply(
        lambda x: bool(x) and not _is_summary_name(x)
    )
    data["customer_name"] = data["customer_name"].where(_mask_real, other=None)
    data["customer_name"] = data["customer_name"].ffill().fillna("")

    # ── 4. Drop rows with no assigned customer and all summary rows ───────
    data = data[data["customer_name"].str.strip().ne("")].copy()
    data = data[~data["customer_name"].apply(_is_summary_name)].copy()

    # ── 5. Build stable grouping key from normalised name ─────────────────
    data["_cust_std"] = (
        data["customer_name"]
        .str.replace(r"\s+", " ", regex=True)
        .str.strip()
        .str.upper()
    )

    # ── 6. Normalize dien_giai for "Số dư cuối kỳ" matching ──────────────
    if "dien_giai" in data.columns:
        data["dien_giai"] = data["dien_giai"].astype(str)

    # ── 7. Extract total_debt — group by customer_name_std ────────────────
    # Grouping on _cust_std (a name key, not a position counter) ensures all
    # rows for the same customer — including the closing balance row — belong
    # to one group, regardless of how many times the name appears in the file.
    debt_by_cust: dict[str, float] = {}
    for cust_std, group in data.groupby("_cust_std"):
        debt_by_cust[str(cust_std)] = _extract_total_debt(group)

    # ── 8. Deduplicate: exactly one row per unique customer_name_std ──────
    df_out = (
        data.drop_duplicates(subset=["_cust_std"])
        [["customer_name", "_cust_std"]]
        .copy()
        .reset_index(drop=True)
    )
    df_out["total_debt"] = df_out["_cust_std"].map(debt_by_cust).fillna(0.0)

    print(f"[INFO] Chi tiết: {len(df_out)} customers extracted")
    print(f"[INFO] Total debt sum: {df_out['total_debt'].sum():,.0f}")

    # ── 7. Derive remaining output columns ────────────────────────────────
    def _make_code(name: str) -> str:
        h = hashlib.md5(name.strip().upper().encode("utf-8")).hexdigest()[:8].upper()
        return f"KH_{h}"

    df_out["customer_code"] = df_out["customer_name"].apply(_make_code)
    df_out["entity_type"] = "customer"  # phải thu = receivables → always customer
    df_out["snapshot_date"] = snapshot_date.date()
    df_out["customer_name_std"] = df_out["_cust_std"]
    df_out = df_out.drop(columns=["_cust_std"])
    df_out["address"] = ""

    # Aging buckets are unavailable in chi tiết format.
    # gold_aging_features does not use them, so 0.0 is safe.
    for col in [
        "no_due_date_debt",
        "before_due_0_30", "before_due_31_60", "before_due_61_90",
        "before_due_91_120", "before_due_over_120", "before_due_total",
        "overdue_1_30", "overdue_31_60", "overdue_61_90",
        "overdue_91_120", "overdue_over_120", "overdue_total",
    ]:
        df_out[col] = 0.0

    return df_out


# ─── Schema normalizer ────────────────────────────────────────────────────────

def _normalize_output(df: pd.DataFrame) -> pd.DataFrame:
    """Enforce OUTPUT_COLS schema. Missing columns filled with '' or 0.0."""
    _str_cols = {"customer_code", "customer_name", "customer_name_std", "address", "entity_type"}
    for col in OUTPUT_COLS:
        if col not in df.columns:
            df[col] = "" if col in _str_cols else 0.0
    return df[OUTPUT_COLS].copy()


# ─── Entry point ──────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Bronze layer: cong_no")
    parser.add_argument("--company-id", default=None, help="Tenant company ID")
    args = parser.parse_args()
    company_id = (args.company_id or "").strip() or None

    raw_path, out_dir = _resolve_paths(company_id)
    out_path = os.path.join(out_dir, "part-00000.snappy.parquet")
    success_flag = os.path.join(out_dir, "_SUCCESS")

    snapshot_date = pd.Timestamp.today().normalize()

    if company_id:
        print(f"[bronze_cong_no] company_id={company_id}")
    else:
        print("[bronze_cong_no] No company_id — using legacy global paths")
    print(f"[bronze_cong_no] raw={raw_path}")
    print(f"[bronze_cong_no] out={out_dir}")
    print(f"[bronze_cong_no] snapshot={snapshot_date.date()}")

    if not Path(raw_path).exists():
        print(
            f"ERROR: phan_tich_cong_no...parquet không tồn tại: {raw_path}\n"
            f"Hãy upload file và chạy excel_to_raw.py --company-id {company_id or ''} trước.",
            file=sys.stderr,
        )
        sys.exit(1)

    print(f"[INFO] Reading {raw_path}")
    df_raw = pd.read_parquet(raw_path)

    fmt = _detect_format(df_raw)
    print(f"[INFO] Detected format: {fmt}")

    if fmt == "tuoi_no":
        df = _parse_tuoi_no(df_raw, snapshot_date)
    else:
        df = _parse_chitiet(df_raw, snapshot_date)

    df = _normalize_output(df)

    if os.path.exists(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    df.to_parquet(out_path, engine="pyarrow", compression="snappy", index=False)
    open(success_flag, "w").close()

    # ── Report ────────────────────────────────────────────────────────────
    print()
    print("=" * 60)
    print(f"[OK] Saved to {out_dir}")
    print(f"[OK] Total rows after cleaning: {len(df)}")
    print()
    print("PHÂN LOẠI ENTITY")
    print("-" * 60)
    summary = df.groupby("entity_type").agg(
        so_dong=("customer_code", "count"),
        tong_no=("total_debt", "sum")
    )
    print(summary.to_string())

    print()
    print("CHỈ TÍNH KHÁCH HÀNG (entity_type='customer')")
    print("-" * 60)
    customers = df[df["entity_type"] == "customer"]
    print(f"Số KH: {len(customers)}")
    print(f"Tổng nợ KH: {customers['total_debt'].sum():,.0f} VND")
    if fmt == "tuoi_no":
        print(f"Tổng overdue KH: {customers['overdue_total'].sum():,.0f} VND")
        print(f"Tổng before_due KH: {customers['before_due_total'].sum():,.0f} VND")
        print(f"Tổng no_due_date KH: {customers['no_due_date_debt'].sum():,.0f} VND")

    print()
    print("TOP 5 KH NỢ CAO NHẤT")
    print("-" * 60)
    top5 = customers.nlargest(5, "total_debt")[["customer_code", "customer_name", "total_debt"]]
    print(top5.to_string(index=False))


if __name__ == "__main__":
    main()

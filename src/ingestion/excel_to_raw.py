import argparse
import os
import sys
from pathlib import Path

import pandas as pd

LEGACY_LANDING_DIR = "data/landing"
LEGACY_RAW_DIR = "data/raw"

FILE_CONFIGS = {
    "Hoa_don.xlsx": {"output": "hoa_don.parquet", "skiprows": 2},
    "Ban_hang.xlsx": {"output": "ban_hang.parquet", "skiprows": 2},
    "Thu_tien_gui.xlsx": {"output": "thu_tien_gui.parquet", "skiprows": 2},
    "Thu_tien_mat.xlsx": {"output": "thu_tien_mat.parquet", "skiprows": 2},
    "Danh_sach_khach_hang.xlsx": {"output": "khach_hang.parquet", "skiprows": 2},
    "Cong_no_tuoi_no.xlsx": {
        "output": "phan_tich_cong_no_phai_thu_theo_tuoi_no.parquet",
        "skiprows": 2,
    },
    # Chi tiết format: real column headers land at row 7 of the MISA export.
    "Chi_tiet_cong_no_phai_thu_khach_hang.xlsx": {
        "output": "phan_tich_cong_no_phai_thu_theo_tuoi_no.parquet",
        "skiprows": 7,
    },
}

# ─── Schema validation ────────────────────────────────────────────────────────
# Maps logical_name (= output without .parquet) → list of acceptable column sets.
# A file passes if actual columns are a SUPERSET of AT LEAST ONE set in the list.
REQUIRED_SIGNATURES: dict[str, list[frozenset]] = {
    "ban_hang": [
        frozenset({"Ngày hạch toán", "Số chứng từ", "Tổng tiền thanh toán"}),  # Schema A — Sales Journal
        frozenset({"Ngày hóa đơn", "Giá trị hóa đơn"}),                        # Schema B — Invoice List
    ],
    "thu_tien_gui": [
        frozenset({"Đối tượng", "Ngày hạch toán", "Số chứng từ", "Số tiền"}),
    ],
    "thu_tien_mat": [
        frozenset({"Đối tượng", "Ngày hạch toán", "Số chứng từ", "Số tiền"}),
    ],
    "khach_hang": [
        frozenset({"Mã khách hàng", "Tên khách hàng"}),
    ],
    "hoa_don": [
        frozenset({"Ngày hóa đơn", "Số hóa đơn", "Khách hàng", "Giá trị hóa đơn"}),
    ],
}

_ACTION_HINTS: dict[str, str] = {
    "ban_hang": (
        "Hãy upload file Bán hàng (Sổ bán hàng hoặc Danh sách hóa đơn điện tử) "
        "xuất từ MISA > Bán hàng > Sổ bán hàng."
    ),
    "thu_tien_gui": (
        "Hãy upload đúng file Phiếu thu chuyển khoản xuất từ MISA > Quỹ > Phiếu thu."
    ),
    "thu_tien_mat": (
        "Hãy upload đúng file Phiếu thu tiền mặt xuất từ MISA > Quỹ > Phiếu thu."
    ),
    "khach_hang": (
        "Hãy upload file Danh sách khách hàng xuất từ MISA > Danh mục > Khách hàng."
    ),
    "hoa_don": (
        "Hãy upload file Hóa đơn điện tử (báo cáo hóa đơn) xuất từ MISA > Hóa đơn."
    ),
}


def _validate_schema_signature(df: pd.DataFrame, excel_name: str, logical_name: str) -> str | None:
    """Check df columns against REQUIRED_SIGNATURES for logical_name.

    Returns None if validation passes (or no signature defined for this file type).
    Returns a human-readable error string if validation fails — caller should
    print to stderr and sys.exit(1).
    """
    sigs = REQUIRED_SIGNATURES.get(logical_name)
    if sigs is None:
        return None  # no rule defined → pass through

    actual_cols = set(df.columns)

    for sig in sigs:
        if sig.issubset(actual_cols):
            return None  # at least one signature satisfied → OK

    # ── Build error message ──────────────────────────────────────────────────
    lines = [
        f"ERROR: File {excel_name} không khớp schema expected cho {logical_name}",
        "",
        "Expected one of:",
    ]
    for sig in sigs:
        lines.append(f"  * {sorted(sig)}")

    # Show up to 30 actual columns for debugging
    sorted_cols = sorted(str(c) for c in actual_cols)
    shown = sorted_cols[:30]
    lines.append("")
    lines.append(
        f"Detected columns ({len(actual_cols)} total"
        + (f", first 30 shown" if len(actual_cols) > 30 else "")
        + "):"
    )
    lines.append(f"  {shown}")

    # Heuristic: many Unnamed columns → likely an aging/pivot MISA export
    unnamed_count = sum(1 for c in actual_cols if str(c).startswith("Unnamed:"))
    if unnamed_count >= 10:
        lines.append("")
        lines.append(
            f"Heuristic: Detected possible aging receivables report "
            f"({unnamed_count} unnamed columns)."
        )
        lines.append(
            "  File này có vẻ là báo cáo phân tích công nợ tuổi nợ, "
            "không phải dữ liệu giao dịch."
        )

    action = _ACTION_HINTS.get(logical_name, "Hãy kiểm tra lại loại file và thử lại.")
    lines.append("")
    lines.append(f"Action: {action}")

    return "\n".join(lines)


# ─── Path resolution ──────────────────────────────────────────────────────────

def _configure_stdout():
    # Avoid Windows cp1252 crashes when printing Vietnamese column names.
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def _resolve_dirs(company_id: str | None) -> tuple[str, str]:
    """Return (landing_dir, raw_dir) for the given company_id.

    With company_id  → data/companies/{company_id}/landing  &  .../raw
    Without          → legacy data/landing  &  data/raw  (backward compat)
    """
    if not company_id:
        return LEGACY_LANDING_DIR, LEGACY_RAW_DIR

    # Prefer app.company_paths so resolve_disk_folder (COMPANY_FOLDER_MAP) is respected.
    try:
        _root = Path(__file__).resolve().parents[2]
        if str(_root) not in sys.path:
            sys.path.insert(0, str(_root))
        from app.company_paths import get_landing_dir, get_raw_dir
        return str(get_landing_dir(company_id)), str(get_raw_dir(company_id))
    except ImportError:
        # Fallback: construct path manually without the folder-map lookup.
        _root = Path(__file__).resolve().parents[2]
        base = _root / "data" / "companies" / company_id
        return str(base / "landing"), str(base / "raw")


def main():
    _configure_stdout()

    parser = argparse.ArgumentParser(description="Excel → raw parquet ingestion")
    parser.add_argument("--company-id", default=None, help="Tenant company ID")
    args = parser.parse_args()
    company_id = (args.company_id or "").strip() or None

    landing_dir, raw_dir = _resolve_dirs(company_id)

    if company_id:
        print(f"[excel_to_raw] company_id={company_id}")
    else:
        print("[excel_to_raw] No company_id — using legacy global paths")
    print(f"[excel_to_raw] landing={landing_dir}")
    print(f"[excel_to_raw] raw    ={raw_dir}")

    os.makedirs(raw_dir, exist_ok=True)

    processed = 0
    for excel_name, cfg in FILE_CONFIGS.items():
        in_path = os.path.join(landing_dir, excel_name)
        out_path = os.path.join(raw_dir, cfg["output"])

        if not os.path.isfile(in_path):
            print(f"SKIP (not found): {excel_name}")
            continue

        print(f"\nReading: {excel_name}")

        try:
            df = pd.read_excel(in_path, skiprows=cfg["skiprows"])
        except Exception as e:
            print(f"ERROR reading {excel_name}: {e}", file=sys.stderr)
            sys.exit(1)

        df = df.dropna(axis=0, how="all")
        df = df.dropna(axis=1, how="all")
        df = df.reset_index(drop=True)

        # Ép toàn bộ raw về string để tránh lỗi mixed types từ Excel
        df = df.astype("string")

        # ── Schema validation — BEFORE writing to disk ────────────────────
        logical_name = cfg["output"].replace(".parquet", "")
        schema_err = _validate_schema_signature(df, excel_name, logical_name)
        if schema_err:
            print(schema_err, file=sys.stderr)
            sys.exit(1)
        # ─────────────────────────────────────────────────────────────────

        print("Columns:", list(df.columns))
        print(f"Rows: {len(df)}")
        print(f"Saving: {out_path}")

        df.to_parquet(out_path, index=False)
        processed += 1

    if processed == 0:
        print("ERROR: Không tìm thấy file nào trong landing directory.", file=sys.stderr)
        sys.exit(1)

    print(f"\nDONE ingestion clean. Processed {processed} file(s).")


if __name__ == "__main__":
    main()

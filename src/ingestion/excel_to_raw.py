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
    # tạm thời bỏ file công nợ khỏi pipeline chính
}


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

import threading
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BASE_DIR = PROJECT_ROOT / "data" / "companies"

_tls = threading.local()

# ═══════════════════════════════════════════════════════════
# MAPPING: company_id (DB) → folder name (filesystem)
# ═══════════════════════════════════════════════════════════
# Khi thêm công ty mới, thêm 1 dòng vào đây.
# Hoặc nếu folder name đúng bằng company_id → không cần thêm.
COMPANY_FOLDER_MAP = {
    # Giữ workspace demo cố định cho công ty Phương Bắc (tài khoản demo cũ).
    "VLXD2025": "company_1_phuong_bac",
}

# Chỉ dùng cho dữ liệu seed/demo lịch sử khi chưa có company_id rõ ràng.
# Không dùng để map tenant runtime theo MST vì có thể trộn dữ liệu giữa các công ty cùng tax.
TAX_CODE_TO_FOLDER = {
    "2301165009": "company_1_phuong_bac",  # Phương Bắc — sql/fiam_schema_FULL.sql
}


def _mapped_folder_for_company_id(cid: str) -> str | None:
    """Tra COMPANY_FOLDER_MAP; MySQL có thể trả id khác hoa/thường so với key trong map."""
    if not cid:
        return None
    if cid in COMPANY_FOLDER_MAP:
        return COMPANY_FOLDER_MAP[cid]
    up = cid.upper()
    for key, folder in COMPANY_FOLDER_MAP.items():
        if str(key).upper() == up:
            return folder
    return None


def set_tenant_tax_for_request(tax_code: str | None) -> None:
    """Gắn MST cho thread hiện tại — dùng khi resolve path nếu company_id chưa map."""
    if tax_code is None or str(tax_code).strip() == "":
        if hasattr(_tls, "tax"):
            delattr(_tls, "tax")
        return
    _tls.tax = str(tax_code).strip()


def clear_tenant_tax_for_request() -> None:
    if hasattr(_tls, "tax"):
        delattr(_tls, "tax")


def resolve_disk_folder(company_id, tax_hint: str | None = None) -> str:
    """
    Resolve company_id (+ optional MST) → tên folder trên disk.
    tax_hint: nếu khác None thì dùng giá trị này; None thì đọc thread-local (request scope).
    """
    cid = str(company_id).strip() if company_id is not None else ""
    mapped = _mapped_folder_for_company_id(cid)
    if mapped:
        return mapped
    # IMPORTANT:
    # Nếu đã có company_id (và không nằm trong map explicit), luôn tách workspace theo chính company_id.
    # Tránh trường hợp công ty mới đăng ký có cùng MST với seed/demo bị map nhầm vào cùng thư mục.
    if cid:
        return cid

    if tax_hint is not None:
        t = str(tax_hint).strip() if tax_hint else ""
    else:
        raw = getattr(_tls, "tax", None)
        t = str(raw).strip() if raw is not None and str(raw).strip() else ""
    if t and t in TAX_CODE_TO_FOLDER:
        return TAX_CODE_TO_FOLDER[t]
    return cid


def _resolve_folder(company_id) -> str:
    """Resolve company_id → tên folder thực tế trên disk."""
    return resolve_disk_folder(company_id, None)


def get_company_dir(company_id):
    """Trả về path đến thư mục công ty."""
    return BASE_DIR / _resolve_folder(company_id)


def get_company_path(company_id, sub_path: str):
    """Trả về path đến file con trong thư mục công ty."""
    return get_company_dir(company_id) / sub_path


def get_landing_dir(company_id):
    return get_company_dir(company_id) / "landing"


def get_raw_dir(company_id):
    return get_company_dir(company_id) / "raw"


def get_bronze_dir(company_id):
    return get_company_dir(company_id) / "bronze"


def get_silver_dir(company_id):
    return get_company_dir(company_id) / "silver"


def get_gold_dir(company_id):
    return get_company_dir(company_id) / "gold"


def get_marts_dir(company_id):
    return get_company_dir(company_id) / "marts"


def get_models_dir(company_id):
    return get_company_dir(company_id) / "models"


def get_project_root():
    return PROJECT_ROOT


def get_reports_dir():
    return PROJECT_ROOT / "reports"


def get_global_models_dir():
    return PROJECT_ROOT / "models"

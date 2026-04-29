from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BASE_DIR = PROJECT_ROOT / "data" / "companies"


def get_company_dir(company_id: int):
    return BASE_DIR / f"company_{company_id}_phuong_bac"


def get_company_path(company_id: int, sub_path: str):
    return get_company_dir(company_id) / sub_path


def get_landing_dir(company_id: int):
    return get_company_dir(company_id) / "landing"


def get_raw_dir(company_id: int):
    return get_company_dir(company_id) / "raw"


def get_silver_dir(company_id: int):
    return get_company_dir(company_id) / "silver"


def get_gold_dir(company_id: int):
    return get_company_dir(company_id) / "gold"


def get_marts_dir(company_id: int):
    return get_company_dir(company_id) / "marts"


def get_models_dir(company_id: int):
    return get_company_dir(company_id) / "models"
"""Shared industry intelligence — single source of truth for industry/sector debt grouping.

Both Dashboard and Copilot must call build_industry_debt_groups() instead of
maintaining local keyword-matching or column-checking logic.
"""
from __future__ import annotations

import logging
import unicodedata
from typing import Optional

import pandas as pd

logger = logging.getLogger(__name__)

_INDUSTRY_COL_CANDIDATES = (
    "industry", "sector", "business_sector", "customer_segment", "customer_group"
)

_CONSTRUCTION_KW = (
    "xay dung", "xay lap", "thi cong", "co khi", "betong", "be tong",
    "vat lieu", "xd ", " xd", "ncc vl",
)
_TRADING_KW = ("thuong mai", " thuong mai", "tm ", " tm", "phan phoi", "mua ban", " logistics")
_MANUFACTURING_KW = ("san xuat", "che bien", "nha may", "diet may")
_SERVICES_KW = ("dich vu", "tu van", "bao tri", "van tai")


def _norm_vn(s: str) -> str:
    t = unicodedata.normalize("NFD", str(s or "").strip())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return " ".join(t.lower().split())


def keyword_bucket_vn(customer_name: str) -> str:
    """Classify a customer into an industry group by keyword-matching their name."""
    n = _norm_vn(customer_name)
    if any(k in n for k in _CONSTRUCTION_KW):
        return "Xây dựng / vật liệu"
    if any(k in n for k in _TRADING_KW):
        return "Thương mại"
    if any(k in n for k in _MANUFACTURING_KW):
        return "Sản xuất"
    if any(k in n for k in _SERVICES_KW):
        return "Dịch vụ"
    return "Khác"


def _fmt_bn(v: float) -> str:
    if v >= 1e9:
        return f"{v / 1e9:.2f} tỷ"
    if v >= 1e6:
        return f"{v / 1e6:.0f} triệu"
    return f"{v:,.0f} đ"


def build_industry_debt_groups(df: pd.DataFrame) -> dict:
    """Compute industry-level debt groups from a mart dataframe.

    Priority:
      1. Use an explicit industry/sector column if present in df.
      2. Fall back to keyword-based classification of customer_name.
      3. Return source="none" if neither is possible.

    Returns:
      {
        "source":       "raw_column" | "keyword_grouping" | "none",
        "industry_col": str | None,
        "groups": [
          {
            "industry_name":           str,
            "total_outstanding":       float,
            "total_outstanding_fmt":   str,
            "percentage_of_portfolio": float,
            "customer_count":          int,
            "risky_outstanding":       float,
            "high_risk_customer_count": int,
            "avg_risk_score":          float,
            "overdue_customer_count":  int,
          }, ...
        ]
      }
    """
    if df is None or df.empty or "outstanding" not in df.columns:
        return {"source": "none", "industry_col": None, "groups": []}

    work = df[df["outstanding"] > 0].copy()
    if work.empty:
        return {"source": "none", "industry_col": None, "groups": []}

    industry_col: Optional[str] = next(
        (c for c in _INDUSTRY_COL_CANDIDATES if c in work.columns), None
    )
    if industry_col is not None:
        source = "raw_column"
        work["_grp"] = work[industry_col].fillna("Khác").astype(str)
    elif "customer_name" in work.columns:
        source = "keyword_grouping"
        work["_grp"] = work["customer_name"].apply(keyword_bucket_vn)
    else:
        return {"source": "none", "industry_col": None, "groups": []}

    _risk_col_candidates = ("risk_score_100", "collection_risk_score", "behavioral_warning_score")
    risk_col = next((c for c in _risk_col_candidates if c in work.columns), None)
    if risk_col and risk_col != "risk_score_100":
        import logging as _logging
        _log = _logging.getLogger(__name__)
        print(f"[TRACE_RISK_FIELD_MAPPING] industry_intelligence context=general resolved_col={risk_col}", flush=True)
        _log.info("[TRACE_RISK_FIELD_MAPPING] industry_intelligence resolved_col=%s", risk_col)
    over_col = "days_overdue" if "days_overdue" in work.columns else None
    total_portfolio = float(work["outstanding"].sum())

    groups: list[dict] = []
    for ind_name, grp in work.groupby("_grp"):
        total_out = float(grp["outstanding"].sum())
        risky_out = 0.0
        high_risk_ct = 0
        avg_score = 0.0
        overdue_ct = 0

        if risk_col:
            mask_risky = grp[risk_col] >= 70
            risky_out = float(grp.loc[mask_risky, "outstanding"].sum())
            high_risk_ct = int(mask_risky.sum())
            avg_score = round(float(grp[risk_col].mean()), 1)
        if over_col:
            overdue_ct = int((grp[over_col] > 0).sum())

        groups.append({
            "industry_name":            str(ind_name),
            "total_outstanding":        total_out,
            "total_outstanding_fmt":    _fmt_bn(total_out),
            "percentage_of_portfolio":  round(total_out / total_portfolio * 100, 1) if total_portfolio > 0 else 0.0,
            "customer_count":           len(grp),
            "risky_outstanding":        risky_out,
            "high_risk_customer_count": high_risk_ct,
            "avg_risk_score":           avg_score,
            "overdue_customer_count":   overdue_ct,
        })

    groups.sort(key=lambda x: -x["total_outstanding"])
    top_group = groups[0]["industry_name"] if groups else "N/A"

    logger.info(
        "[TRACE_INDUSTRY_INTELLIGENCE] source=%s industry_col=%s n_groups=%d top_group=%s",
        source, industry_col, len(groups), top_group,
    )
    print(
        f"[TRACE_INDUSTRY_INTELLIGENCE] source={source} industry_col={industry_col} "
        f"n_groups={len(groups)} top_group={top_group}",
        flush=True,
    )

    return {
        "source":       source,
        "industry_col": industry_col,
        "groups":       groups,
    }

"""Vietnam public holiday calendar formatted for Prophet forecasting."""
from __future__ import annotations

import pandas as pd

# ── Lunar New Year dates in Gregorian calendar ───────────────────────────────
# First day of Tết Nguyên Đán per year; extend this dict to add new years.
_TET_DATES: dict[int, tuple[int, int, int]] = {
    2021: (2021, 2, 12),
    2022: (2022, 2,  1),
    2023: (2023, 1, 22),
    2024: (2024, 2, 10),
    2025: (2025, 1, 29),
    2026: (2026, 2, 17),
    2027: (2027, 2,  6),
}

_TET_LOWER_WINDOW: int = -5
_TET_UPPER_WINDOW: int = 7

# ── Fixed public holidays: (holiday_name, month, day) ───────────────────────
_FIXED_HOLIDAYS: list[tuple[str, int, int]] = [
    ("Tết Dương Lịch",          1,  1),
    ("Ngày Giải Phóng 30/4",    4, 30),
    ("Ngày Quốc Tế Lao Động",   5,  1),
    ("Ngày Quốc Khánh 2/9",     9,  2),
]

_FIXED_LOWER_WINDOW: int = 0
_FIXED_UPPER_WINDOW: int = 1


def build_tet_holidays(years: list[int] | None = None) -> pd.DataFrame:
    """Build Tết Nguyên Đán holiday rows for Prophet.

    Each year generates one anchor row; Prophet expands the window
    automatically via ``lower_window`` / ``upper_window``.

    Args:
        years: Calendar years to include. Defaults to all keys in
            ``_TET_DATES`` (2021–2027). Years not present in ``_TET_DATES``
            raise :class:`ValueError`.

    Returns:
        DataFrame with columns ``holiday``, ``ds``, ``lower_window``,
        ``upper_window``.

    Raises:
        ValueError: If any requested year has no defined Tết date.
    """
    if years is None:
        years = list(_TET_DATES.keys())

    undefined = [y for y in years if y not in _TET_DATES]
    if undefined:
        raise ValueError(
            f"Tết Gregorian date not defined for year(s): {undefined}. "
            "Add entries to _TET_DATES in vietnam_holidays.py."
        )

    rows = [
        {
            "holiday": "Tết Nguyên Đán",
            "ds": pd.Timestamp(*_TET_DATES[year]),
            "lower_window": _TET_LOWER_WINDOW,
            "upper_window": _TET_UPPER_WINDOW,
        }
        for year in years
    ]
    return pd.DataFrame(rows)


def build_fixed_holidays(
    years: list[int] | None = None,
    *,
    start_year: int = 2021,
    end_year: int = 2027,
) -> pd.DataFrame:
    """Build fixed-date Vietnamese public holiday rows for Prophet.

    Args:
        years: Explicit list of years. If ``None``, falls back to
            ``range(start_year, end_year + 1)``.
        start_year: Inclusive start year when ``years`` is ``None``.
        end_year: Inclusive end year when ``years`` is ``None``.

    Returns:
        DataFrame with columns ``holiday``, ``ds``, ``lower_window``,
        ``upper_window``.
    """
    year_range: list[int] | range = years if years is not None else range(start_year, end_year + 1)

    rows = [
        {
            "holiday": name,
            "ds": pd.Timestamp(year, month, day),
            "lower_window": _FIXED_LOWER_WINDOW,
            "upper_window": _FIXED_UPPER_WINDOW,
        }
        for year in year_range
        for name, month, day in _FIXED_HOLIDAYS
    ]
    return pd.DataFrame(rows)


def get_vietnam_holidays(
    start_year: int = 2021,
    end_year: int = 2027,
) -> pd.DataFrame:
    """Return a combined Prophet-compatible holiday DataFrame for Vietnam.

    Merges fixed public holidays and Tết Nguyên Đán for the given year range.
    Only Tết years present in ``_TET_DATES`` are included; years outside
    that dict are silently skipped for Tết (fixed holidays still cover all
    years in the range).

    Args:
        start_year: First calendar year to include (inclusive).
        end_year: Last calendar year to include (inclusive).

    Returns:
        DataFrame with columns ``holiday``, ``ds``, ``lower_window``,
        ``upper_window`` sorted by ``ds``.

    Example:
        >>> from prophet import Prophet
        >>> holidays = get_vietnam_holidays(2021, 2027)
        >>> model = Prophet(holidays=holidays)
    """
    years = list(range(start_year, end_year + 1))
    tet_years = [y for y in years if y in _TET_DATES]

    fixed_df = build_fixed_holidays(years=years)
    tet_df = build_tet_holidays(years=tet_years)

    return (
        pd.concat([fixed_df, tet_df], ignore_index=True)
        .sort_values("ds")
        .reset_index(drop=True)
    )

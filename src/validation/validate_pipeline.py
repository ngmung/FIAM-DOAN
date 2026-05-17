"""Data Validation Layer — Spark-native ETL quality gate.

Pipeline position: Bronze Ingestion → **[THIS MODULE]** → Silver Cleansing

Provides distributed, Spark-native assertions with zero external dependencies.
Each public function minimises Spark actions; the orchestrator accumulates
results and raises only on CRITICAL failures so non-blocking rules never
crash the pipeline.
"""

from __future__ import annotations

import logging
import sys
import time
from dataclasses import dataclass, field
from typing import Any

from pyspark.sql import DataFrame
from pyspark.sql import functions as F
from pyspark.sql.types import StructType

# ──────────────────────────────────────────────────────────────────────────────
# Structured logging
# ──────────────────────────────────────────────────────────────────────────────


class _StructuredFormatter(logging.Formatter):
    """Enterprise log formatter that injects layer/rule context fields."""

    _FMT = (
        "%(asctime)s | %(levelname)-8s | %(name)s "
        "| layer=%(layer)-16s | rule=%(rule)-34s | %(message)s"
    )
    _DATE = "%Y-%m-%dT%H:%M:%S"

    def __init__(self) -> None:
        super().__init__(fmt=self._FMT, datefmt=self._DATE)

    def format(self, record: logging.LogRecord) -> str:  # noqa: A003
        record.__dict__.setdefault("layer", "-")
        record.__dict__.setdefault("rule", "-")
        return super().format(record)


def _build_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(_StructuredFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.DEBUG)
        logger.propagate = False
    return logger


_log = _build_logger(__name__)

# ──────────────────────────────────────────────────────────────────────────────
# Constants
# ──────────────────────────────────────────────────────────────────────────────

PASS = "PASS"
FAIL = "FAIL"
WARNING = "WARNING"
ERROR = "ERROR"
CRITICAL = "CRITICAL"

DEFAULT_MAX_NULL_RATIO: float = 0.01

# ──────────────────────────────────────────────────────────────────────────────
# Exceptions
# ──────────────────────────────────────────────────────────────────────────────


class DataQualityError(RuntimeError):
    """Raised when one or more CRITICAL validation rules fail.

    Attributes:
        failed_rules: List of rule keys that triggered the failure.
    """

    def __init__(self, message: str, failed_rules: list[str]) -> None:
        super().__init__(message)
        self.failed_rules = failed_rules


# ──────────────────────────────────────────────────────────────────────────────
# Result type
# ──────────────────────────────────────────────────────────────────────────────

ValidationResult = dict[str, Any]
"""Structured result dict.

Schema::

    {
        "status":       "PASS" | "FAIL",
        "severity":     "WARNING" | "ERROR" | "CRITICAL",
        "failed_count": int,   # -1 signals an unexpected exception
        "details":      str,
    }
"""


def _make_result(
    *,
    status: str,
    severity: str,
    failed_count: int,
    details: str,
) -> ValidationResult:
    return {
        "status": status,
        "severity": severity,
        "failed_count": failed_count,
        "details": details,
    }


# ──────────────────────────────────────────────────────────────────────────────
# Rule configuration dataclasses
# ──────────────────────────────────────────────────────────────────────────────


@dataclass
class SchemaRule:
    """Schema validation rule for one named table.

    Attributes:
        table_name: Key in ``df_dict`` that maps to the target DataFrame.
        expected_schema: Required columns and their Spark data types.
        severity: Failure severity (default CRITICAL — wrong schema halts pipeline).
    """

    table_name: str
    expected_schema: StructType
    severity: str = CRITICAL


@dataclass
class NullRateRule:
    """Null-rate threshold rule for critical columns in one named table.

    Attributes:
        table_name: Key in ``df_dict``.
        critical_columns: Columns where nulls must stay below the threshold.
        max_null_ratio: Maximum allowed null fraction (0.0–1.0).
        severity: Failure severity (default ERROR).
    """

    table_name: str
    critical_columns: list[str]
    max_null_ratio: float = DEFAULT_MAX_NULL_RATIO
    severity: str = ERROR


@dataclass
class RangeRule:
    """Numeric range rule for columns in one named table.

    Attributes:
        table_name: Key in ``df_dict``.
        rules: ``{col_name: {"min": value, "max": value}}``.
               Either ``"min"`` or ``"max"`` may be omitted.
        severity: Failure severity (default WARNING).

    Example::

        RangeRule(
            table_name="invoices",
            rules={
                "invoice_amount": {"min": 0, "max": 1_000_000_000},
                "days_overdue":   {"min": -90, "max": 365},
            },
        )
    """

    table_name: str
    rules: dict[str, dict[str, float]]
    severity: str = WARNING


@dataclass
class ReferentialIntegrityRule:
    """Foreign-key integrity rule between two named tables.

    Attributes:
        child_table: Key in ``df_dict`` holding the foreign key.
        parent_table: Key in ``df_dict`` holding the primary key.
        child_key: Foreign key column name in the child table.
        parent_key: Primary key column name in the parent table.
        severity: Failure severity (default ERROR).
    """

    child_table: str
    parent_table: str
    child_key: str
    parent_key: str
    severity: str = ERROR


@dataclass
class TemporalRule:
    """Temporal ordering rule between two date/timestamp columns.

    Attributes:
        table_name: Key in ``df_dict``.
        before_col: Column expected to be chronologically earlier.
        after_col: Column expected to be chronologically later.
        severity: Failure severity (default WARNING).
    """

    table_name: str
    before_col: str
    after_col: str
    severity: str = WARNING


@dataclass
class ValidationSuiteConfig:
    """Full rule configuration for one ``run_validation_suite`` call.

    Each list is optional; omit rule lists that do not apply to a layer.

    Attributes:
        schema_rules: One entry per table requiring schema validation.
        null_rate_rules: One entry per table requiring null-rate checks.
        range_rules: One entry per table requiring numeric range checks.
        referential_integrity_rules: One entry per FK relationship.
        temporal_rules: One entry per temporal ordering constraint.
    """

    schema_rules: list[SchemaRule] = field(default_factory=list)
    null_rate_rules: list[NullRateRule] = field(default_factory=list)
    range_rules: list[RangeRule] = field(default_factory=list)
    referential_integrity_rules: list[ReferentialIntegrityRule] = field(default_factory=list)
    temporal_rules: list[TemporalRule] = field(default_factory=list)


# ──────────────────────────────────────────────────────────────────────────────
# Internal implementations — return ValidationResult (used by public API + suite)
# ──────────────────────────────────────────────────────────────────────────────


def _run_schema_validation(
    df: DataFrame,
    expected_schema: StructType,
    severity: str,
    layer: str,
) -> ValidationResult:
    """Pure schema comparison — zero Spark actions triggered."""
    extra = {"layer": layer, "rule": "schema_validation"}
    t0 = time.perf_counter()

    actual = {f.name: f.dataType for f in df.schema.fields}
    expected = {f.name: f.dataType for f in expected_schema.fields}

    missing = sorted(set(expected) - set(actual))
    mismatched = {
        col: (str(actual[col]), str(expected[col]))
        for col in expected
        if col in actual and actual[col] != expected[col]
    }
    failed_count = len(missing) + len(mismatched)
    elapsed = time.perf_counter() - t0

    _log.debug("Schema diff elapsed=%.4fs", elapsed, extra=extra)

    if not missing and not mismatched:
        msg = f"All {len(expected)} columns present with correct types."
        _log.info("%s", msg, extra=extra)
        return _make_result(status=PASS, severity=severity, failed_count=0, details=msg)

    parts: list[str] = []
    if missing:
        _log.error("Missing columns: %s", missing, extra=extra)
        parts.append(f"missing_columns={missing}")

    for col_name, (actual_type, expected_type) in mismatched.items():
        _log.error(
            "Type mismatch column='%s': actual=%s expected=%s",
            col_name, actual_type, expected_type,
            extra=extra,
        )
        parts.append(f"type_mismatch[{col_name}]=(actual={actual_type}, expected={expected_type})")

    return _make_result(
        status=FAIL,
        severity=severity,
        failed_count=failed_count,
        details="; ".join(parts),
    )


def _run_null_rate_check(
    df: DataFrame,
    critical_columns: list[str],
    max_null_ratio: float,
    severity: str,
    layer: str,
) -> ValidationResult:
    """Single distributed aggregation — ONE Spark action (collect 1 row)."""
    extra = {"layer": layer, "rule": "null_rate"}

    absent = [c for c in critical_columns if c not in df.columns]
    if absent:
        raise ValueError(
            f"[{layer}] null_rate: columns not in DataFrame: {absent}"
        )

    t0 = time.perf_counter()

    # Build all null-count expressions + total in one SELECT — avoids repeated scans.
    # Alias uses positional index to guard against special characters in col names.
    agg_exprs = [
        F.count(F.when(F.col(c).isNull(), F.lit(1))).alias(f"__n{i}")
        for i, c in enumerate(critical_columns)
    ]
    agg_exprs.append(F.count(F.lit(1)).alias("__total"))

    row = df.select(agg_exprs).collect()[0]  # single action: 1-row aggregate
    total: int = row["__total"]
    elapsed = time.perf_counter() - t0

    _log.debug(
        "Null-rate agg: total_rows=%d elapsed=%.3fs", total, elapsed, extra=extra
    )

    failing: list[str] = []
    total_null_violations = 0

    for i, col_name in enumerate(critical_columns):
        null_count: int = row[f"__n{i}"] or 0
        ratio = null_count / total if total > 0 else 0.0

        if ratio > max_null_ratio:
            _log.warning(
                "NULL threshold exceeded: column='%s' null_count=%d ratio=%.4f threshold=%.4f",
                col_name, null_count, ratio, max_null_ratio,
                extra=extra,
            )
            failing.append(col_name)
            total_null_violations += null_count
        else:
            _log.info(
                "Column '%s': null_count=%d ratio=%.4f <= %.4f — OK",
                col_name, null_count, ratio, max_null_ratio,
                extra=extra,
            )

    if not failing:
        return _make_result(
            status=PASS,
            severity=severity,
            failed_count=0,
            details=(
                f"All {len(critical_columns)} columns within null threshold {max_null_ratio:.4f}."
            ),
        )

    return _make_result(
        status=FAIL,
        severity=severity,
        failed_count=total_null_violations,
        details=(
            f"Columns exceeding null_ratio>{max_null_ratio}: {failing}; "
            f"total_null_violations={total_null_violations}."
        ),
    )


def _run_range_check(
    df: DataFrame,
    rules: dict[str, dict[str, float]],
    severity: str,
    layer: str,
) -> ValidationResult:
    """Single distributed aggregation across all columns — ONE Spark action."""
    extra = {"layer": layer, "rule": "range_check"}

    absent = [c for c in rules if c not in df.columns]
    if absent:
        raise ValueError(f"[{layer}] range_check: columns not in DataFrame: {absent}")

    t0 = time.perf_counter()

    agg_exprs: list[Any] = []
    effective_cols: list[str] = []

    for idx, (col_name, bounds) in enumerate(rules.items()):
        lo = bounds.get("min")
        hi = bounds.get("max")

        violation_parts: list[Any] = []
        if lo is not None:
            violation_parts.append(F.col(col_name) < F.lit(float(lo)))
        if hi is not None:
            violation_parts.append(F.col(col_name) > F.lit(float(hi)))

        if not violation_parts:
            _log.warning(
                "No bounds specified for column '%s' — skipped.", col_name, extra=extra
            )
            continue

        # Combine: violation if below min OR above max
        violation_expr = violation_parts[0]
        for part in violation_parts[1:]:
            violation_expr = violation_expr | part

        # Exclude NULLs — they are not range violations
        agg_exprs.append(
            F.sum(
                F.when(F.col(col_name).isNotNull() & violation_expr, F.lit(1)).otherwise(F.lit(0))
            ).alias(f"__r{idx}")
        )
        effective_cols.append(col_name)

    if not agg_exprs:
        return _make_result(
            status=PASS,
            severity=severity,
            failed_count=0,
            details="No effective range rules to evaluate.",
        )

    row = df.select(agg_exprs).collect()[0]  # single action: 1-row aggregate
    elapsed = time.perf_counter() - t0
    _log.debug("Range-check agg elapsed=%.3fs", elapsed, extra=extra)

    failing: dict[str, int] = {}
    effective_idx = 0
    for col_name in rules:
        if col_name not in effective_cols:
            continue
        count: int = row[f"__r{effective_idx}"] or 0
        bounds = rules[col_name]
        lo_label = bounds.get("min", "-∞")
        hi_label = bounds.get("max", "+∞")

        if count > 0:
            _log.warning(
                "Range violation: column='%s' bounds=[%s, %s] invalid_rows=%d",
                col_name, lo_label, hi_label, count,
                extra=extra,
            )
            failing[col_name] = count
        else:
            _log.info(
                "Column '%s' range=[%s, %s]: 0 violations — OK",
                col_name, lo_label, hi_label,
                extra=extra,
            )
        effective_idx += 1

    if not failing:
        return _make_result(
            status=PASS,
            severity=severity,
            failed_count=0,
            details=f"All {len(effective_cols)} columns within specified ranges.",
        )

    total_violations = sum(failing.values())
    return _make_result(
        status=FAIL,
        severity=severity,
        failed_count=total_violations,
        details=(
            "Range violations: "
            + "; ".join(f"{col}={cnt}" for col, cnt in failing.items())
            + f". total_invalid_rows={total_violations}"
        ),
    )


def _run_referential_integrity_check(
    df_child: DataFrame,
    df_parent: DataFrame,
    child_key: str,
    parent_key: str,
    severity: str,
    layer: str,
) -> ValidationResult:
    """Distributed anti-join — ONE Spark action, no full collect()."""
    extra = {"layer": layer, "rule": "referential_integrity"}

    if child_key not in df_child.columns:
        raise ValueError(
            f"[{layer}] ref_integrity: child_key='{child_key}' "
            f"not in child DataFrame columns: {df_child.columns}"
        )
    if parent_key not in df_parent.columns:
        raise ValueError(
            f"[{layer}] ref_integrity: parent_key='{parent_key}' "
            f"not in parent DataFrame columns: {df_parent.columns}"
        )

    t0 = time.perf_counter()

    # Project only key columns before the join to minimise shuffle volume.
    child_keys = (
        df_child
        .select(F.col(child_key).alias("__ck"))
        .filter(F.col(child_key).isNotNull())
    )
    parent_keys = (
        df_parent
        .select(F.col(parent_key).alias("__pk"))
        .distinct()
    )

    orphan_count: int = (
        child_keys
        .join(parent_keys, child_keys["__ck"] == parent_keys["__pk"], "left_anti")
        .count()
    )

    elapsed = time.perf_counter() - t0
    _log.debug(
        "Anti-join: child_key='%s' parent_key='%s' elapsed=%.3fs",
        child_key, parent_key, elapsed,
        extra=extra,
    )

    if orphan_count == 0:
        msg = f"child.{child_key} → parent.{parent_key}: 0 orphan rows."
        _log.info("%s", msg, extra=extra)
        return _make_result(status=PASS, severity=severity, failed_count=0, details=msg)

    msg = (
        f"child.{child_key} → parent.{parent_key}: "
        f"{orphan_count} orphan row(s) — values absent in parent."
    )
    _log.error("%s", msg, extra=extra)
    return _make_result(status=FAIL, severity=severity, failed_count=orphan_count, details=msg)


def _run_temporal_check(
    df: DataFrame,
    before_col: str,
    after_col: str,
    severity: str,
    layer: str,
) -> ValidationResult:
    """NULL-safe temporal check — ONE Spark action (count on filtered result)."""
    extra = {"layer": layer, "rule": "temporal_logic"}

    for col_name in (before_col, after_col):
        if col_name not in df.columns:
            raise ValueError(
                f"[{layer}] temporal_logic: column '{col_name}' not in DataFrame."
            )

    t0 = time.perf_counter()

    # Rows where either column is NULL are excluded (NULL = unknown date, not a violation).
    violation_count: int = (
        df
        .filter(F.col(before_col).isNotNull() & F.col(after_col).isNotNull())
        .filter(F.col(before_col) > F.col(after_col))
        .count()
    )

    elapsed = time.perf_counter() - t0
    _log.debug(
        "Temporal check elapsed=%.3fs before='%s' after='%s'",
        elapsed, before_col, after_col,
        extra=extra,
    )

    if violation_count == 0:
        msg = f"{before_col} <= {after_col}: 0 temporal violations."
        _log.info("%s", msg, extra=extra)
        return _make_result(status=PASS, severity=severity, failed_count=0, details=msg)

    msg = (
        f"Temporal violation: {before_col} > {after_col} "
        f"in {violation_count} row(s) (expected <=)."
    )
    _log.warning("%s", msg, extra=extra)
    return _make_result(status=FAIL, severity=severity, failed_count=violation_count, details=msg)


# ──────────────────────────────────────────────────────────────────────────────
# Public API — thin wrappers over internal implementations
# ──────────────────────────────────────────────────────────────────────────────


def validate_schema(
    df: DataFrame,
    expected_schema: StructType,
    layer: str = "-",
) -> bool:
    """Validate that a DataFrame matches the expected StructType.

    Compares column names and data types without triggering any Spark action.
    Logs each missing column and each type mismatch at ERROR level.

    Args:
        df: Spark DataFrame to validate.
        expected_schema: StructType defining required columns and their types.
        layer: Pipeline layer name injected into structured log output.

    Returns:
        ``True`` if all expected columns exist with correct types; ``False``
        on any mismatch.
    """
    return _run_schema_validation(df, expected_schema, CRITICAL, layer)["status"] == PASS


def check_null_rate(
    df: DataFrame,
    critical_columns: list[str],
    max_null_ratio: float = DEFAULT_MAX_NULL_RATIO,
    layer: str = "-",
) -> bool:
    """Check null rates for critical columns using a single distributed aggregation.

    Triggers exactly **one** Spark action: ``collect()`` on a single aggregated
    row that computes null counts and total rows for all columns in one pass.

    Args:
        df: Spark DataFrame to validate.
        critical_columns: Columns where null rates must stay below the threshold.
        max_null_ratio: Maximum allowed null fraction (default 0.01 = 1 %).
        layer: Pipeline layer name injected into structured log output.

    Returns:
        ``True`` if all columns pass; ``False`` if any column exceeds the
        threshold.

    Raises:
        ValueError: If any column in *critical_columns* is absent from *df*.
    """
    return (
        _run_null_rate_check(df, critical_columns, max_null_ratio, ERROR, layer)["status"] == PASS
    )


def check_range_rules(
    df: DataFrame,
    rules: dict[str, dict[str, float]],
    layer: str = "-",
) -> bool:
    """Validate numeric columns against min/max bounds in a single distributed pass.

    Builds one CASE/WHEN aggregation expression per column and collects a
    single 1-row result, avoiding repeated full scans. NULL values are never
    counted as range violations.

    Args:
        df: Spark DataFrame to validate.
        rules: ``{col_name: {"min": value, "max": value}}``.
               Either ``"min"`` or ``"max"`` may be omitted per column.
        layer: Pipeline layer name injected into structured log output.

    Returns:
        ``True`` if all columns have zero range violations; ``False`` otherwise.

    Raises:
        ValueError: If any column in *rules* is absent from *df*.

    Example::

        check_range_rules(df, {
            "invoice_amount": {"min": 0, "max": 1_000_000_000},
            "days_overdue":   {"min": -90, "max": 365},
        })
    """
    return _run_range_check(df, rules, WARNING, layer)["status"] == PASS


def check_referential_integrity(
    df_child: DataFrame,
    df_parent: DataFrame,
    child_key: str,
    parent_key: str,
    layer: str = "-",
) -> bool:
    """Validate foreign-key integrity using a distributed Spark anti-join.

    Projects only the key columns before joining to minimise shuffle volume.
    Excludes NULL child-key values from the check. Triggers **one** Spark
    action (``count`` on the anti-join result). Never calls ``collect()`` on
    the full DataFrames.

    Args:
        df_child: DataFrame holding the foreign key column.
        df_parent: DataFrame holding the referenced primary key column.
        child_key: Foreign key column name in *df_child*.
        parent_key: Primary key column name in *df_parent*.
        layer: Pipeline layer name injected into structured log output.

    Returns:
        ``True`` if all non-null child keys exist in the parent; ``False``
        otherwise.

    Raises:
        ValueError: If *child_key* or *parent_key* is absent from its
        respective DataFrame.
    """
    return (
        _run_referential_integrity_check(
            df_child, df_parent, child_key, parent_key, ERROR, layer
        )["status"] == PASS
    )


def check_temporal_logic(
    df: DataFrame,
    before_col: str,
    after_col: str,
    layer: str = "-",
) -> bool:
    """Validate that *before_col* <= *after_col* for all non-null row pairs.

    NULL-safe: rows where either column is NULL are excluded from the check
    (NULL represents an unknown date, not an ordering violation). Triggers
    **one** Spark action (``count`` on the filtered result).

    Args:
        df: Spark DataFrame to validate.
        before_col: Column expected to be chronologically earlier.
        after_col: Column expected to be chronologically later.
        layer: Pipeline layer name injected into structured log output.

    Returns:
        ``True`` if no temporal violations are found; ``False`` otherwise.

    Raises:
        ValueError: If *before_col* or *after_col* is absent from *df*.
    """
    return _run_temporal_check(df, before_col, after_col, WARNING, layer)["status"] == PASS


# ──────────────────────────────────────────────────────────────────────────────
# Orchestrator
# ──────────────────────────────────────────────────────────────────────────────


def run_validation_suite(
    layer_name: str,
    df_dict: dict[str, DataFrame],
    config: ValidationSuiteConfig | None = None,
) -> dict[str, ValidationResult]:
    """Orchestrate and execute a full validation suite for one pipeline layer.

    Executes all configured rules in order, accumulates structured results,
    logs a summary, and raises :class:`DataQualityError` only when at least
    one CRITICAL rule fails. WARNING and ERROR failures are recorded without
    stopping the pipeline.

    Result keys follow the pattern::

        "schema|<table>"
        "null_rate|<table>"
        "range|<table>"
        "ref_integrity|<child>-><parent>|<child_key>"
        "temporal|<table>|<before>-><after>"

    Args:
        layer_name: Pipeline layer identifier (e.g. ``"bronze"``,
            ``"silver_invoices"``).
        df_dict: Mapping of table names to their Spark DataFrames.
        config: Full rule configuration. Returns an empty dict when ``None``.

    Returns:
        Dict mapping rule keys to :data:`ValidationResult` dicts, each
        containing ``status``, ``severity``, ``failed_count``, and
        ``details``.

    Raises:
        DataQualityError: When one or more CRITICAL rules fail.
    """
    if config is None:
        _log.warning(
            "No ValidationSuiteConfig provided — all rules skipped.",
            extra={"layer": layer_name, "rule": "-"},
        )
        return {}

    suite_start = time.perf_counter()
    results: dict[str, ValidationResult] = {}
    critical_failures: list[str] = []
    base_extra = {"layer": layer_name, "rule": "suite_orchestrator"}

    _log.info(
        "Validation suite START | layer=%s | tables=%s",
        layer_name, sorted(df_dict),
        extra=base_extra,
    )

    def _record(key: str, result: ValidationResult) -> None:
        results[key] = result
        if result["status"] == FAIL and result["severity"] == CRITICAL:
            critical_failures.append(key)

    def _table_missing(table_name: str, severity: str, key: str) -> bool:
        """Return True and register a FAIL result when the table is absent."""
        if table_name not in df_dict:
            _log.error("Table '%s' not found in df_dict.", table_name, extra=base_extra)
            _record(
                key,
                _make_result(
                    status=FAIL,
                    severity=severity,
                    failed_count=0,
                    details=f"Table '{table_name}' missing from df_dict.",
                ),
            )
            return True
        return False

    # ── Schema rules ──────────────────────────────────────────────────────────
    for rule in config.schema_rules:
        key = f"schema|{rule.table_name}"
        if _table_missing(rule.table_name, rule.severity, key):
            continue
        try:
            _record(
                key,
                _run_schema_validation(
                    df_dict[rule.table_name], rule.expected_schema, rule.severity, layer_name
                ),
            )
        except Exception as exc:
            _log.exception(
                "Unexpected error in schema validation for '%s': %s",
                rule.table_name, exc,
                extra=base_extra,
            )
            _record(
                key,
                _make_result(
                    status=FAIL, severity=rule.severity, failed_count=-1,
                    details=f"Exception: {exc}",
                ),
            )

    # ── Null-rate rules ───────────────────────────────────────────────────────
    for rule in config.null_rate_rules:
        key = f"null_rate|{rule.table_name}"
        if _table_missing(rule.table_name, rule.severity, key):
            continue
        try:
            _record(
                key,
                _run_null_rate_check(
                    df_dict[rule.table_name],
                    rule.critical_columns,
                    rule.max_null_ratio,
                    rule.severity,
                    layer_name,
                ),
            )
        except Exception as exc:
            _log.exception(
                "Unexpected error in null-rate check for '%s': %s",
                rule.table_name, exc,
                extra=base_extra,
            )
            _record(
                key,
                _make_result(
                    status=FAIL, severity=rule.severity, failed_count=-1,
                    details=f"Exception: {exc}",
                ),
            )

    # ── Range rules ───────────────────────────────────────────────────────────
    for rule in config.range_rules:
        key = f"range|{rule.table_name}"
        if _table_missing(rule.table_name, rule.severity, key):
            continue
        try:
            _record(
                key,
                _run_range_check(
                    df_dict[rule.table_name], rule.rules, rule.severity, layer_name
                ),
            )
        except Exception as exc:
            _log.exception(
                "Unexpected error in range check for '%s': %s",
                rule.table_name, exc,
                extra=base_extra,
            )
            _record(
                key,
                _make_result(
                    status=FAIL, severity=rule.severity, failed_count=-1,
                    details=f"Exception: {exc}",
                ),
            )

    # ── Referential integrity rules ───────────────────────────────────────────
    for rule in config.referential_integrity_rules:
        key = f"ref_integrity|{rule.child_table}->{rule.parent_table}|{rule.child_key}"
        child_missing = rule.child_table not in df_dict
        parent_missing = rule.parent_table not in df_dict

        if child_missing or parent_missing:
            absent = [t for t, m in ((rule.child_table, child_missing), (rule.parent_table, parent_missing)) if m]
            _log.error("Tables missing from df_dict: %s", absent, extra=base_extra)
            _record(
                key,
                _make_result(
                    status=FAIL, severity=rule.severity, failed_count=0,
                    details=f"Tables missing from df_dict: {absent}.",
                ),
            )
            continue

        try:
            _record(
                key,
                _run_referential_integrity_check(
                    df_dict[rule.child_table],
                    df_dict[rule.parent_table],
                    rule.child_key,
                    rule.parent_key,
                    rule.severity,
                    layer_name,
                ),
            )
        except Exception as exc:
            _log.exception(
                "Unexpected error in ref-integrity check '%s'->'%s': %s",
                rule.child_table, rule.parent_table, exc,
                extra=base_extra,
            )
            _record(
                key,
                _make_result(
                    status=FAIL, severity=rule.severity, failed_count=-1,
                    details=f"Exception: {exc}",
                ),
            )

    # ── Temporal rules ────────────────────────────────────────────────────────
    for rule in config.temporal_rules:
        key = f"temporal|{rule.table_name}|{rule.before_col}->{rule.after_col}"
        if _table_missing(rule.table_name, rule.severity, key):
            continue
        try:
            _record(
                key,
                _run_temporal_check(
                    df_dict[rule.table_name],
                    rule.before_col,
                    rule.after_col,
                    rule.severity,
                    layer_name,
                ),
            )
        except Exception as exc:
            _log.exception(
                "Unexpected error in temporal check for '%s': %s",
                rule.table_name, exc,
                extra=base_extra,
            )
            _record(
                key,
                _make_result(
                    status=FAIL, severity=rule.severity, failed_count=-1,
                    details=f"Exception: {exc}",
                ),
            )

    # ── Suite summary ─────────────────────────────────────────────────────────
    elapsed = time.perf_counter() - suite_start
    passed = sum(1 for r in results.values() if r["status"] == PASS)
    failed = len(results) - passed

    _log.info(
        "Validation suite COMPLETE | layer=%s | total=%d passed=%d failed=%d critical=%d elapsed=%.2fs",
        layer_name, len(results), passed, failed, len(critical_failures), elapsed,
        extra=base_extra,
    )

    if critical_failures:
        raise DataQualityError(
            f"[{layer_name}] {len(critical_failures)} CRITICAL validation failure(s): "
            f"{critical_failures}",
            failed_rules=critical_failures,
        )

    return results

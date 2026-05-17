"""
Serving Layer / Marts Tables – validation test suite (PRO 3.0 Roadmap).

Covers 7 serving tables stored as Parquet under data/gold/:
  risk_score_table, early_warning_table, collection_priority_table,
  customer_explainability_table, feature_contribution_table,
  scenario_forecast_table, recommendation_table

Test categories
---------------
1. Grain Verification    – no duplicate grain keys
2. Critical Columns      – all required columns are present
3. Foreign Key           – customer_id references are valid (anti-join)
4. Business Rules        – domain-level invariants and thresholds

NOTE: The `spark` fixture is defined here because tests/conftest.py does not
yet expose one.  Once a shared SparkSession fixture is added to conftest.py,
remove the definition below to avoid fixture shadowing.

All tests are marked `integration` and auto-skip when the required Parquet
paths are absent, so the CI green-path is never blocked by missing pipeline
output.
"""
import sys

sys.stdout.reconfigure(encoding="utf-8")

import pytest
from pathlib import Path
from pyspark.sql import DataFrame, SparkSession
import pyspark.sql.functions as F

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

_ROOT = Path(__file__).resolve().parents[1]
_GOLD = _ROOT / "data" / "gold"
_CUSTOMERS_PATH = _ROOT / "data" / "raw" / "customers.parquet"

_TABLE_PATHS: dict[str, Path] = {
    "risk_score_table":              _GOLD / "risk_score_table",
    "early_warning_table":           _GOLD / "early_warning_table",
    "collection_priority_table":     _GOLD / "collection_priority_table",
    "customer_explainability_table": _GOLD / "customer_explainability_table",
    "feature_contribution_table":    _GOLD / "feature_contribution_table",
    "scenario_forecast_table":       _GOLD / "scenario_forecast_table",
    "recommendation_table":          _GOLD / "recommendation_table",
}

pytestmark = pytest.mark.integration

# ---------------------------------------------------------------------------
# SparkSession fixture (module-scoped for speed)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def spark() -> SparkSession:  # noqa: F811  (shadows conftest if one is added later)
    session = (
        SparkSession.builder.master("local[2]")
        .appName("test_serving_tables")
        .config("spark.sql.shuffle.partitions", "2")
        .config("spark.ui.enabled", "false")
        .config("spark.driver.memory", "1g")
        .getOrCreate()
    )
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()

# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

def _read(spark: SparkSession, table_name: str) -> DataFrame:
    """Load a serving-table Parquet directory; skip the test if path is absent."""
    path = _TABLE_PATHS[table_name]
    if not path.exists():
        pytest.skip(
            f"Serving table not found – run pipeline first: {path}"
        )
    return spark.read.parquet(str(path))


def _assert_columns_exist(df: DataFrame, required: list[str], table: str) -> None:
    missing = [c for c in required if c not in df.columns]
    assert not missing, (
        f"[{table}] Missing required columns: {missing}. "
        f"Actual schema: {df.columns}"
    )


def _assert_no_duplicates(df: DataFrame, grain: list[str], table: str) -> None:
    total = df.count()
    distinct = df.select(*grain).distinct().count()
    assert total == distinct, (
        f"[{table}] Grain violation on {grain}: "
        f"{total} total rows vs {distinct} distinct grain combos "
        f"({total - distinct} duplicates)"
    )


def _orphan_count(df: DataFrame, ref_df: DataFrame, fk: str = "customer_id") -> int:
    """Return number of rows in df whose fk value is absent in ref_df."""
    return (
        df.select(fk)
        .join(ref_df.select(F.col(fk)), on=fk, how="left_anti")
        .count()
    )

# ---------------------------------------------------------------------------
# Table fixtures  (module-scoped so Parquet is read once per test session)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def customers_ref(spark: SparkSession) -> DataFrame:
    if not _CUSTOMERS_PATH.exists():
        pytest.skip(f"Reference customers table not found: {_CUSTOMERS_PATH}")
    return spark.read.parquet(str(_CUSTOMERS_PATH))


@pytest.fixture(scope="module")
def risk_score_df(spark):
    return _read(spark, "risk_score_table")


@pytest.fixture(scope="module")
def early_warning_df(spark):
    return _read(spark, "early_warning_table")


@pytest.fixture(scope="module")
def collection_priority_df(spark):
    return _read(spark, "collection_priority_table")


@pytest.fixture(scope="module")
def customer_explainability_df(spark):
    return _read(spark, "customer_explainability_table")


@pytest.fixture(scope="module")
def feature_contribution_df(spark):
    return _read(spark, "feature_contribution_table")


@pytest.fixture(scope="module")
def scenario_forecast_df(spark):
    return _read(spark, "scenario_forecast_table")


@pytest.fixture(scope="module")
def recommendation_df(spark):
    return _read(spark, "recommendation_table")

# ---------------------------------------------------------------------------
# 1. Grain Verification
# ---------------------------------------------------------------------------

class TestGrainVerification:
    """Each serving table must have a unique, well-defined grain."""

    def test_risk_score_table_grain(self, risk_score_df):
        _assert_no_duplicates(
            risk_score_df, ["customer_id", "snapshot_month"], "risk_score_table"
        )

    def test_early_warning_table_grain(self, early_warning_df):
        _assert_no_duplicates(
            early_warning_df, ["customer_id", "snapshot_month"], "early_warning_table"
        )

    def test_collection_priority_table_grain(self, collection_priority_df):
        _assert_no_duplicates(
            collection_priority_df,
            ["customer_id", "snapshot_month"],
            "collection_priority_table",
        )

    def test_customer_explainability_table_grain(self, customer_explainability_df):
        _assert_no_duplicates(
            customer_explainability_df,
            ["customer_id", "snapshot_month"],
            "customer_explainability_table",
        )

    def test_feature_contribution_table_grain(self, feature_contribution_df):
        _assert_no_duplicates(
            feature_contribution_df,
            ["customer_id", "snapshot_month", "feature_name"],
            "feature_contribution_table",
        )

    def test_scenario_forecast_table_grain(self, scenario_forecast_df):
        _assert_no_duplicates(
            scenario_forecast_df,
            ["scenario_id", "forecast_month"],
            "scenario_forecast_table",
        )

    def test_recommendation_table_grain(self, recommendation_df):
        _assert_no_duplicates(
            recommendation_df,
            ["customer_id", "recommendation_type", "created_at"],
            "recommendation_table",
        )

# ---------------------------------------------------------------------------
# 2. Critical Columns Check
# ---------------------------------------------------------------------------

class TestCriticalColumns:
    """Every serving table must expose its full contract of required columns."""

    def test_risk_score_table_columns(self, risk_score_df):
        _assert_columns_exist(
            risk_score_df,
            [
                "customer_id", "snapshot_month", "risk_probability",
                "risk_score", "risk_level", "score_change_vs_prev",
            ],
            "risk_score_table",
        )

    def test_early_warning_table_columns(self, early_warning_df):
        _assert_columns_exist(
            early_warning_df,
            [
                "customer_id", "snapshot_month", "early_warning_probability",
                "early_warning_score", "warning_band", "warning_reason_summary",
            ],
            "early_warning_table",
        )

    def test_collection_priority_table_columns(self, collection_priority_df):
        _assert_columns_exist(
            collection_priority_df,
            [
                "customer_id", "snapshot_month", "priority_score", "priority_rank",
                "priority_bucket", "expected_cash_recovery", "recommended_action",
            ],
            "collection_priority_table",
        )

    def test_customer_explainability_table_columns(self, customer_explainability_df):
        _assert_columns_exist(
            customer_explainability_df,
            [
                "customer_id", "snapshot_month", "top_factor_1",
                "top_factor_2", "top_factor_3", "narrative_summary",
            ],
            "customer_explainability_table",
        )

    def test_feature_contribution_table_columns(self, feature_contribution_df):
        _assert_columns_exist(
            feature_contribution_df,
            [
                "customer_id", "snapshot_month", "feature_name",
                "contribution_value", "contribution_rank", "direction",
            ],
            "feature_contribution_table",
        )

    def test_scenario_forecast_table_columns(self, scenario_forecast_df):
        _assert_columns_exist(
            scenario_forecast_df,
            [
                "scenario_id", "forecast_month", "scenario_name",
                "baseline_value", "scenario_value", "delta_value", "delta_pct",
            ],
            "scenario_forecast_table",
        )

    def test_recommendation_table_columns(self, recommendation_df):
        _assert_columns_exist(
            recommendation_df,
            [
                "customer_id", "recommendation_type", "recommendation_text",
                "priority_level", "created_at", "expires_at",
            ],
            "recommendation_table",
        )

# ---------------------------------------------------------------------------
# 3. Foreign Key Validation  (anti-join against customers reference table)
# ---------------------------------------------------------------------------

class TestForeignKeyValidation:
    """
    customer_id in every table that carries it must exist in the customers
    reference table.  scenario_forecast_table has no customer_id – skipped.
    """

    def test_risk_score_table_fk(self, risk_score_df, customers_ref):
        n = _orphan_count(risk_score_df, customers_ref)
        assert n == 0, (
            f"[risk_score_table] {n} orphan customer_id(s) absent from customers table"
        )

    def test_early_warning_table_fk(self, early_warning_df, customers_ref):
        n = _orphan_count(early_warning_df, customers_ref)
        assert n == 0, (
            f"[early_warning_table] {n} orphan customer_id(s) absent from customers table"
        )

    def test_collection_priority_table_fk(self, collection_priority_df, customers_ref):
        n = _orphan_count(collection_priority_df, customers_ref)
        assert n == 0, (
            f"[collection_priority_table] {n} orphan customer_id(s) absent from customers table"
        )

    def test_customer_explainability_table_fk(self, customer_explainability_df, customers_ref):
        n = _orphan_count(customer_explainability_df, customers_ref)
        assert n == 0, (
            f"[customer_explainability_table] {n} orphan customer_id(s) absent from customers table"
        )

    def test_feature_contribution_table_fk(self, feature_contribution_df, customers_ref):
        n = _orphan_count(feature_contribution_df, customers_ref)
        assert n == 0, (
            f"[feature_contribution_table] {n} orphan customer_id(s) absent from customers table"
        )

    def test_recommendation_table_fk(self, recommendation_df, customers_ref):
        n = _orphan_count(recommendation_df, customers_ref)
        assert n == 0, (
            f"[recommendation_table] {n} orphan customer_id(s) absent from customers table"
        )

    # scenario_forecast_table intentionally excluded – no customer_id column.

# ---------------------------------------------------------------------------
# 4. Business Rule Assertions
# ---------------------------------------------------------------------------

class TestBusinessRules:
    """Domain-level invariants that must hold for the data to be operationally safe."""

    # ---- collection_priority_table ----------------------------------------

    def test_p1_escalate_now_cap(self, collection_priority_df):
        """
        'P1 - Escalate Now' customers must not exceed 30% of the total
        for the latest snapshot_month.  Breaching this threshold means the
        Collections team is overloaded and Priority Score calibration is needed.
        """
        latest_month = (
            collection_priority_df
            .select(F.max("snapshot_month").alias("m"))
            .first()["m"]
        )
        latest = collection_priority_df.filter(F.col("snapshot_month") == latest_month)
        total = latest.count()

        if total == 0:
            pytest.skip(
                "collection_priority_table has no rows for the latest snapshot_month"
            )

        p1_count = latest.filter(F.col("priority_bucket") == "P1 - Escalate Now").count()
        p1_ratio = p1_count / total

        assert p1_ratio <= 0.30, (
            f"[collection_priority_table] COLLECTIONS WORKLOAD OVERLOADED – "
            f"'P1 - Escalate Now' is {p1_ratio:.1%} of customers "
            f"({p1_count}/{total}) in snapshot_month={latest_month}, "
            f"exceeding the 30% cap.  "
            f"Re-calibrate Priority Score to reduce P1 bucket size."
        )

    # ---- risk_score_table -------------------------------------------------

    def test_risk_probability_range(self, risk_score_df):
        """risk_probability must be in [0.0, 1.0]."""
        bad = risk_score_df.filter(
            (F.col("risk_probability") < 0.0) | (F.col("risk_probability") > 1.0)
        ).count()
        assert bad == 0, (
            f"[risk_score_table] {bad} rows with risk_probability outside [0, 1]"
        )

    def test_risk_score_non_negative(self, risk_score_df):
        """risk_score must be >= 0."""
        bad = risk_score_df.filter(F.col("risk_score") < 0).count()
        assert bad == 0, (
            f"[risk_score_table] {bad} rows with negative risk_score"
        )

    # ---- early_warning_table ----------------------------------------------

    def test_early_warning_probability_range(self, early_warning_df):
        """early_warning_probability must be in [0.0, 1.0]."""
        bad = early_warning_df.filter(
            (F.col("early_warning_probability") < 0.0)
            | (F.col("early_warning_probability") > 1.0)
        ).count()
        assert bad == 0, (
            f"[early_warning_table] {bad} rows with early_warning_probability outside [0, 1]"
        )

    # ---- feature_contribution_table ---------------------------------------

    def test_contribution_direction_values(self, feature_contribution_df):
        """direction must be one of: positive, negative, neutral (case-insensitive)."""
        valid = {"positive", "negative", "neutral"}
        bad = (
            feature_contribution_df
            .filter(~F.lower(F.col("direction")).isin(*valid))
            .count()
        )
        assert bad == 0, (
            f"[feature_contribution_table] {bad} rows with invalid direction value "
            f"(allowed: {valid})"
        )

    def test_contribution_rank_positive(self, feature_contribution_df):
        """contribution_rank must be >= 1."""
        bad = feature_contribution_df.filter(F.col("contribution_rank") < 1).count()
        assert bad == 0, (
            f"[feature_contribution_table] {bad} rows with contribution_rank < 1"
        )

    # ---- scenario_forecast_table -----------------------------------------

    def test_scenario_delta_consistency(self, scenario_forecast_df):
        """
        delta_value must equal scenario_value - baseline_value
        within a floating-point tolerance of 0.01.
        """
        bad = (
            scenario_forecast_df
            .filter(
                F.abs(
                    F.col("delta_value")
                    - (F.col("scenario_value") - F.col("baseline_value"))
                ) > 0.01
            )
            .count()
        )
        assert bad == 0, (
            f"[scenario_forecast_table] {bad} rows where "
            f"delta_value != scenario_value - baseline_value (tolerance 0.01)"
        )

    # ---- recommendation_table --------------------------------------------

    def test_recommendation_expiry_after_creation(self, recommendation_df):
        """expires_at must be strictly after created_at for every recommendation."""
        bad = (
            recommendation_df
            .filter(F.col("expires_at") <= F.col("created_at"))
            .count()
        )
        assert bad == 0, (
            f"[recommendation_table] {bad} rows where expires_at <= created_at"
        )

    def test_recommendation_text_non_empty(self, recommendation_df):
        """recommendation_text must be a non-empty, non-null string."""
        bad = (
            recommendation_df
            .filter(
                F.col("recommendation_text").isNull()
                | (F.trim(F.col("recommendation_text")) == "")
            )
            .count()
        )
        assert bad == 0, (
            f"[recommendation_table] {bad} rows with null or blank recommendation_text"
        )

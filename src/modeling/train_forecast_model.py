"""Prophet-based monthly revenue forecasting pipeline — PRO 3.0.

Input  : Spark DataFrame  { month_date: date, revenue: double }
Output : Fitted Prophet model + 6-month forecast, both logged to MLflow.
"""
from __future__ import annotations

import logging
import pickle
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

import mlflow
import pandas as pd
from prophet import Prophet

from src.utils.vietnam_holidays import get_vietnam_holidays

if TYPE_CHECKING:
    from pyspark.sql import DataFrame as SparkDataFrame

logger = logging.getLogger(__name__)

# ── Paths ────────────────────────────────────────────────────────────────────
_PROJECT_ROOT: Path = Path(__file__).resolve().parents[2]
_MODEL_DIR: Path = _PROJECT_ROOT / "models" / "forecast"
_MLRUNS_DIR: Path = _PROJECT_ROOT / "mlruns"

# ── Constants ─────────────────────────────────────────────────────────────────
_FORECAST_PERIODS: int = 6
_HOLDOUT_PERIODS: int = 6
_MONTHLY_FREQ: str = "MS"          # month-start anchor
_MLFLOW_EXPERIMENT: str = "prophet_forecast"
_PROPHET_PARAMS: dict = {
    "seasonality_mode": "multiplicative",
    "yearly_seasonality": True,
    "weekly_seasonality": False,
    "daily_seasonality": False,
}


# ── ETL ───────────────────────────────────────────────────────────────────────

def _spark_to_pandas(sdf: "SparkDataFrame") -> pd.DataFrame:
    """Convert Spark DataFrame to pandas and normalise column types.

    Args:
        sdf: Spark DataFrame with ``month_date`` (date) and
            ``revenue`` (double) columns.

    Returns:
        Pandas DataFrame with ``month_date`` as ``datetime64[ns]`` and
        ``revenue`` as ``float64``.

    Raises:
        ValueError: If required columns are missing.
    """
    required = {"month_date", "revenue"}
    missing = required - set(sdf.columns)
    if missing:
        raise ValueError(f"Spark DataFrame is missing columns: {missing}")

    df: pd.DataFrame = sdf.select("month_date", "revenue").toPandas()
    df["month_date"] = pd.to_datetime(df["month_date"])
    df["revenue"] = df["revenue"].astype("float64")
    return df


def _validate_no_duplicates(df: pd.DataFrame) -> None:
    """Raise if any ``month_date`` appears more than once.

    Args:
        df: Pandas DataFrame containing a ``month_date`` column.

    Raises:
        ValueError: Lists the duplicate dates found.
    """
    dupes = df.loc[df.duplicated("month_date"), "month_date"].tolist()
    if dupes:
        raise ValueError(f"Duplicate month_date values detected: {dupes}")


def _fill_missing_periods(df: pd.DataFrame) -> pd.DataFrame:
    """Ensure the time series covers a contiguous monthly range.

    Missing months are inserted and their ``revenue`` values are filled via
    linear interpolation.

    Args:
        df: DataFrame with ``month_date`` (datetime) and ``revenue`` columns,
            no duplicates.

    Returns:
        DataFrame with a complete monthly index, same columns.
    """
    full_index = pd.date_range(
        start=df["month_date"].min(),
        end=df["month_date"].max(),
        freq=_MONTHLY_FREQ,
    )
    df = (
        df.set_index("month_date")
        .reindex(full_index)
        .rename_axis("month_date")
        .reset_index()
    )
    n_missing = int(df["revenue"].isna().sum())
    if n_missing:
        logger.warning("Interpolating %d missing monthly revenue periods.", n_missing)
        df["revenue"] = df["revenue"].interpolate(method="linear")
    return df


def prepare_prophet_dataframe(sdf: "SparkDataFrame") -> pd.DataFrame:
    """Full ETL: Spark → validated, sorted, gap-filled Prophet DataFrame.

    Steps:
        1. Convert Spark DataFrame to pandas.
        2. Validate no duplicate months.
        3. Sort chronologically.
        4. Fill any missing monthly periods.
        5. Rename to ``ds`` / ``y`` as required by Prophet.

    Args:
        sdf: Spark DataFrame with ``month_date`` (date) and
            ``revenue`` (double).

    Returns:
        DataFrame with columns ``ds`` (Timestamp, monthly) and
        ``y`` (float64 revenue).

    Raises:
        ValueError: On missing columns or duplicate months.
    """
    df = _spark_to_pandas(sdf)
    _validate_no_duplicates(df)
    df = df.sort_values("month_date").reset_index(drop=True)
    df = _fill_missing_periods(df)
    df = df.rename(columns={"month_date": "ds", "revenue": "y"})
    logger.info(
        "Prophet input ready: %d rows  [%s → %s]",
        len(df),
        df["ds"].min().date(),
        df["ds"].max().date(),
    )
    return df[["ds", "y"]]


# ── Modelling ─────────────────────────────────────────────────────────────────

def build_prophet_model(holidays: pd.DataFrame) -> Prophet:
    """Instantiate a Prophet model with project-standard hyper-parameters.

    Args:
        holidays: Prophet-compatible holiday DataFrame produced by
            :func:`src.utils.vietnam_holidays.get_vietnam_holidays`.

    Returns:
        Configured, unfitted :class:`Prophet` instance.
    """
    return Prophet(
        holidays=holidays,
        **_PROPHET_PARAMS,
    )


def compute_holdout_mape(
    df: pd.DataFrame,
    holidays: pd.DataFrame,
    n_test: int = _HOLDOUT_PERIODS,
) -> float:
    """Estimate MAPE using a chronological holdout split.

    Trains a fresh Prophet model on all but the last ``n_test`` rows,
    forecasts the held-out period, and returns MAPE.

    Args:
        df: Full ``ds`` / ``y`` DataFrame (Prophet-ready).
        holidays: Holiday calendar passed to the holdout model.
        n_test: Number of tail months held out for evaluation.

    Returns:
        MAPE as a float in ``[0, 1]``. Returns ``1.0`` if the dataset is
        too small to split or all held-out actuals are zero.
    """
    if len(df) <= n_test:
        logger.warning(
            "Dataset has only %d rows; cannot create a %d-period holdout. MAPE=1.0",
            len(df),
            n_test,
        )
        return 1.0

    train_df = df.iloc[:-n_test].copy()
    test_df = df.iloc[-n_test:].copy()

    holdout_model = build_prophet_model(holidays)
    holdout_model.fit(train_df)

    forecast = holdout_model.predict(test_df[["ds"]])
    y_true = test_df["y"].to_numpy()
    y_pred = forecast["yhat"].to_numpy()

    nonzero_mask = y_true != 0
    if not nonzero_mask.any():
        logger.warning("All held-out actuals are zero; returning MAPE=1.0")
        return 1.0

    mape = float(
        abs((y_true[nonzero_mask] - y_pred[nonzero_mask]) / y_true[nonzero_mask]).mean()
    )
    logger.info("Holdout MAPE over %d periods: %.4f", n_test, mape)
    return mape


def forecast_future(
    model: Prophet,
    periods: int = _FORECAST_PERIODS,
) -> pd.DataFrame:
    """Generate a forward-looking monthly forecast from a fitted model.

    Args:
        model: Fitted :class:`Prophet` instance.
        periods: Number of future months to project.

    Returns:
        DataFrame with columns ``ds``, ``yhat``, ``yhat_lower``,
        ``yhat_upper`` for the ``periods`` future months only.
    """
    future = model.make_future_dataframe(periods=periods, freq=_MONTHLY_FREQ)
    forecast = model.predict(future)
    return forecast.tail(periods)[["ds", "yhat", "yhat_lower", "yhat_upper"]].copy()


# ── Persistence ───────────────────────────────────────────────────────────────

def save_model(model: Prophet) -> Path:
    """Persist the fitted Prophet model to ``models/forecast/`` with a timestamp.

    Args:
        model: Fitted :class:`Prophet` instance.

    Returns:
        Absolute :class:`Path` to the saved ``.pkl`` file.
    """
    _MODEL_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    model_path = _MODEL_DIR / f"prophet_{ts}.pkl"
    with model_path.open("wb") as fh:
        pickle.dump(model, fh)
    logger.info("Model persisted: %s", model_path)
    return model_path


# ── MLflow ────────────────────────────────────────────────────────────────────

def _log_to_mlflow(
    *,
    mape: float,
    training_rows: int,
    model_path: Path,
    forecast_df: pd.DataFrame,
) -> str:
    """Log parameters, metrics, and artifacts to MLflow.

    Args:
        mape: Holdout MAPE value.
        training_rows: Number of rows the model was trained on.
        model_path: Path to the serialised ``.pkl`` model file.
        forecast_df: Forward forecast DataFrame to save as CSV artifact.

    Returns:
        MLflow run ID string.
    """
    _MLRUNS_DIR.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(_MLRUNS_DIR.as_uri())
    mlflow.set_experiment(_MLFLOW_EXPERIMENT)

    with mlflow.start_run() as run:
        mlflow.log_params(
            {
                **_PROPHET_PARAMS,
                "forecast_periods": _FORECAST_PERIODS,
                "holdout_periods": _HOLDOUT_PERIODS,
            }
        )
        mlflow.log_metrics(
            {
                "mape": mape,
                "training_rows": float(training_rows),
            }
        )
        mlflow.log_artifact(str(model_path), artifact_path="model")

        forecast_csv = _MODEL_DIR / f"forecast_{run.info.run_id[:8]}.csv"
        forecast_df.to_csv(forecast_csv, index=False)
        mlflow.log_artifact(str(forecast_csv), artifact_path="forecast")

        run_id: str = run.info.run_id

    logger.info("MLflow run completed: run_id=%s  mape=%.4f", run_id, mape)
    return run_id


# ── Public entry point ────────────────────────────────────────────────────────

def train_prophet_model(sdf: "SparkDataFrame") -> dict:
    """End-to-end Prophet forecasting pipeline.

    Orchestrates ETL, model training, MAPE evaluation, forecast generation,
    model persistence, and MLflow tracking in a single call.

    Args:
        sdf: Spark DataFrame with schema
            ``{ month_date: date, revenue: double }``.

    Returns:
        Dictionary with keys:

        - ``mape`` (float): holdout MAPE.
        - ``model_path`` (:class:`pathlib.Path`): saved model location.
        - ``forecast`` (:class:`pd.DataFrame`): 6-month forward forecast.
        - ``run_id`` (str): MLflow run identifier.

    Raises:
        ValueError: Propagated from :func:`prepare_prophet_dataframe` on
            invalid input schema or duplicate months.
    """
    df = prepare_prophet_dataframe(sdf)
    training_rows = len(df)

    holidays = get_vietnam_holidays()

    mape = compute_holdout_mape(df, holidays)

    model = build_prophet_model(holidays)
    model.fit(df)
    logger.info("Prophet model fitted on %d rows.", training_rows)

    forecast_df = forecast_future(model)
    model_path = save_model(model)

    run_id = _log_to_mlflow(
        mape=mape,
        training_rows=training_rows,
        model_path=model_path,
        forecast_df=forecast_df,
    )

    return {
        "mape": mape,
        "model_path": model_path,
        "forecast": forecast_df,
        "run_id": run_id,
    }

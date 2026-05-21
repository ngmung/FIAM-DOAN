"""
src/ml/calibration_wrappers.py

Calibration wrapper classes for the Early Warning model.
=========================================================

Kept in a separate module so that pickle files created during training
can be loaded by the inference service without importing the full
training pipeline (which would pull in XGBoost, MLflow, etc.).

Both train_early_warning_model.py and early_warning_model_service.py
import from this module, ensuring the classes are in sys.modules when
a calibrated model pickle is deserialized.

Wrapper classes
---------------
_IsotonicCalibrated      — post-hoc isotonic regression (1-D monotone)
_PlattCalibrated         — post-hoc logistic (Platt scaling)
_PlattWeightedCalibrated — Platt with class_weight='balanced'
_TemperatureScaled       — divide logits by T (best for overconfident models)
_BetaCalibrated          — logistic on [log(p), log(1-p)] (Kull et al., 2017)
_BinSmoothedIsotonic     — isotonic + Gaussian bin smoothing (reduces overfitting)

All wrappers expose:
  predict_proba(X) → np.ndarray of shape (n, 2)
  __getattr__      → delegates to underlying base model

Helper functions
----------------
_find_optimal_temperature(base_model, X_val, y_val) → float
_fit_beta_calibration(base_model, X_val, y_val)     → _BetaCalibrated
_fit_bin_smoothed_isotonic(base_model, X_val, y_val) → _BinSmoothedIsotonic
"""

from __future__ import annotations

import numpy as np
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression

# ─── Wrappers ─────────────────────────────────────────────────────────────────


class _IsotonicCalibrated:
    """Raw model + isotonic post-hoc calibration."""

    def __init__(self, base_model: object, iso: IsotonicRegression) -> None:
        self._base = base_model
        self._iso  = iso

    def predict_proba(self, X) -> np.ndarray:
        raw = np.clip(self._base.predict_proba(X)[:, 1], 0.0, 1.0)
        cal = np.clip(self._iso.predict(raw), 0.0, 1.0)
        return np.column_stack([1.0 - cal, cal])

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._base, name)


class _PlattCalibrated:
    """Raw model + logistic (Platt) scaling on raw probabilities."""

    def __init__(self, base_model: object, lr: LogisticRegression) -> None:
        self._base = base_model
        self._lr   = lr

    def predict_proba(self, X) -> np.ndarray:
        raw = np.clip(self._base.predict_proba(X)[:, 1], 0.0, 1.0).reshape(-1, 1)
        cal = np.clip(self._lr.predict_proba(raw)[:, 1], 0.0, 1.0)
        return np.column_stack([1.0 - cal, cal])

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._base, name)


class _PlattWeightedCalibrated:
    """Platt scaling with class_weight='balanced' — better for imbalanced targets."""

    def __init__(self, base_model: object, lr: LogisticRegression) -> None:
        self._base = base_model
        self._lr   = lr

    def predict_proba(self, X) -> np.ndarray:
        raw = np.clip(self._base.predict_proba(X)[:, 1], 0.0, 1.0).reshape(-1, 1)
        cal = np.clip(self._lr.predict_proba(raw)[:, 1], 0.0, 1.0)
        return np.column_stack([1.0 - cal, cal])

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._base, name)


class _TemperatureScaled:
    """
    Temperature scaling: p → sigmoid(logit(p) / T).

    T > 1  — softens predictions toward 0.5  (reduces overconfidence)
    T < 1  — sharpens predictions away from 0.5 (use if under-confident)
    T = 1  — identity (no change)

    Ranking is perfectly preserved (monotone transform).
    """

    def __init__(self, base_model: object, temperature: float) -> None:
        self._base = base_model
        self._T    = float(max(temperature, 1e-4))

    def predict_proba(self, X) -> np.ndarray:
        raw   = np.clip(self._base.predict_proba(X)[:, 1], 1e-7, 1.0 - 1e-7)
        logit = np.log(raw / (1.0 - raw))
        cal   = 1.0 / (1.0 + np.exp(-logit / self._T))
        cal   = np.clip(cal, 0.0, 1.0)
        return np.column_stack([1.0 - cal, cal])

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._base, name)


class _BetaCalibrated:
    """
    Beta calibration (Kull et al., 2017).

    Maps raw probability p to calibrated probability using a logistic
    model fitted on [log(p), log(1-p)] as features. Handles boundary
    regions (probabilities near 0 and 1) better than Platt.
    """

    def __init__(self, base_model: object, lr: LogisticRegression) -> None:
        self._base = base_model
        self._lr   = lr

    def predict_proba(self, X) -> np.ndarray:
        raw      = np.clip(self._base.predict_proba(X)[:, 1], 1e-7, 1.0 - 1e-7)
        features = np.column_stack([np.log(raw), np.log(1.0 - raw)])
        cal      = np.clip(self._lr.predict_proba(features)[:, 1], 0.0, 1.0)
        return np.column_stack([1.0 - cal, cal])

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._base, name)


class _BinSmoothedIsotonic:
    """
    Isotonic regression + Gaussian bin smoothing.

    Fits isotonic regression on the validation set, then smooths the
    resulting step function over a 1 000-point grid to reduce overfitting
    on small validation sets (common in time-series splits).
    """

    def __init__(
        self,
        base_model: object,
        iso: IsotonicRegression,
        sigma_pts: int = 40,
    ) -> None:
        self._base = base_model

        # Build smoothed calibration map over a fine grid
        x_grid  = np.linspace(0.0, 1.0, 1000)
        y_iso   = np.clip(iso.predict(x_grid), 0.0, 1.0)
        smoothed = _gaussian_smooth(y_iso, sigma=sigma_pts)
        # Enforce monotonicity after smoothing via a second isotonic pass
        iso2 = IsotonicRegression(out_of_bounds="clip")
        iso2.fit(x_grid, smoothed)
        self._x_grid = x_grid
        self._y_cal  = np.clip(iso2.predict(x_grid), 0.0, 1.0)

    def predict_proba(self, X) -> np.ndarray:
        raw = np.clip(self._base.predict_proba(X)[:, 1], 0.0, 1.0)
        cal = np.clip(np.interp(raw, self._x_grid, self._y_cal), 0.0, 1.0)
        return np.column_stack([1.0 - cal, cal])

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._base, name)


# ─── Smoothing helper ─────────────────────────────────────────────────────────

def _gaussian_smooth(arr: np.ndarray, sigma: int = 40) -> np.ndarray:
    """Apply Gaussian smoothing using scipy if available, else moving average."""
    try:
        from scipy.ndimage import gaussian_filter1d
        return gaussian_filter1d(arr.astype(float), sigma=sigma)
    except ImportError:
        w      = max(3, sigma)
        kernel = np.exp(-0.5 * (np.arange(-(w // 2), w // 2 + 1) / max(sigma / 4, 1)) ** 2)
        kernel /= kernel.sum()
        return np.convolve(arr.astype(float), kernel, mode="same")


# ─── Fit helpers ──────────────────────────────────────────────────────────────

def _find_optimal_temperature(
    base_model: object,
    X_val,
    y_val,
) -> float:
    """
    Find temperature T that minimises NLL on the validation set.
    Uses scipy.optimize.minimize_scalar; falls back to grid search.
    """
    y_arr = np.array(y_val, dtype=float)
    if len(y_arr) < 5 or y_arr.sum() == 0 or y_arr.sum() == len(y_arr):
        return 1.0  # degenerate val set — no calibration possible

    raw   = np.clip(base_model.predict_proba(X_val)[:, 1], 1e-6, 1.0 - 1e-6)
    logit = np.log(raw / (1.0 - raw))

    def _nll(T: float) -> float:
        T = max(float(T), 0.05)
        p = 1.0 / (1.0 + np.exp(-logit / T))
        p = np.clip(p, 1e-7, 1.0 - 1e-7)
        return float(-np.mean(y_arr * np.log(p) + (1.0 - y_arr) * np.log(1.0 - p)))

    try:
        from scipy.optimize import minimize_scalar
        res = minimize_scalar(_nll, bounds=(0.1, 20.0), method="bounded")
        return float(max(0.1, res.x))
    except (ImportError, Exception):
        candidates = np.arange(0.5, 10.1, 0.1)
        return float(min(candidates, key=_nll))


def fit_temperature_scaling(
    base_model: object,
    X_val,
    y_val,
) -> _TemperatureScaled:
    """Return a temperature-scaled wrapper with optimal T."""
    T = _find_optimal_temperature(base_model, X_val, y_val)
    return _TemperatureScaled(base_model, T), T


def fit_beta_calibration(
    base_model: object,
    X_val,
    y_val,
) -> _BetaCalibrated:
    """Return a beta-calibrated wrapper fitted on (X_val, y_val)."""
    y_arr = np.array(y_val, dtype=float)
    raw   = np.clip(base_model.predict_proba(X_val)[:, 1], 1e-7, 1.0 - 1e-7)
    feats = np.column_stack([np.log(raw), np.log(1.0 - raw)])
    lr    = LogisticRegression(C=1.0, max_iter=1000, random_state=42)
    lr.fit(feats, y_arr)
    return _BetaCalibrated(base_model, lr)


def fit_bin_smoothed_isotonic(
    base_model: object,
    X_val,
    y_val,
    sigma_pts: int = 40,
) -> _BinSmoothedIsotonic:
    """Return a bin-smoothed isotonic wrapper fitted on (X_val, y_val)."""
    y_arr    = np.array(y_val, dtype=float)
    val_probs = np.clip(base_model.predict_proba(X_val)[:, 1], 0.0, 1.0)
    iso      = IsotonicRegression(out_of_bounds="clip")
    iso.fit(val_probs, y_arr)
    return _BinSmoothedIsotonic(base_model, iso, sigma_pts=sigma_pts)


def fit_platt_weighted(
    base_model: object,
    X_val,
    y_val,
) -> _PlattWeightedCalibrated:
    """Return a Platt wrapper with class_weight='balanced'."""
    y_arr     = np.array(y_val, dtype=float)
    val_probs = np.clip(base_model.predict_proba(X_val)[:, 1], 0.0, 1.0).reshape(-1, 1)
    lr        = LogisticRegression(
        C=1.0, max_iter=1000, random_state=42, class_weight="balanced"
    )
    lr.fit(val_probs, y_arr)
    return _PlattWeightedCalibrated(base_model, lr)

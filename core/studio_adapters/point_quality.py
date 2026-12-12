# -*- coding: utf-8 -*-
"""
Huber Variance Fit quality gate for Studio delegating configuration defaults
to Bathymetrix-AI's SDB_02_Data_Filtering parameters.
"""

from dataclasses import dataclass
import numpy as np

POLICY = "v8-huber-variance-3sigma-100trials-v1"


@dataclass(frozen=True)
class PointQuality:
    keep: np.ndarray
    reasons: np.ndarray
    ratio: np.ndarray
    residual: np.ndarray
    sigma: np.ndarray
    trend_inlier: np.ndarray
    robust_scale: float


def _phase02_defaults():
    residual_thresh = 3.0
    max_trials = 100
    try:
        try:
            from Bathymetrix_AI.qgis_interface.algorithms.SDB_02_Data_Filtering import SDBModule02
        except (ImportError, ValueError):
            from qgis_interface.algorithms.SDB_02_Data_Filtering import SDBModule02
        alg = SDBModule02()
        alg.initAlgorithm()
        p_res = alg.parameterDefinition("RESIDUAL_THRESHOLD")
        p_tri = alg.parameterDefinition("RANSAC_MAX_TRIALS")
        if p_res is not None:
            residual_thresh = float(p_res.defaultValue())
        if p_tri is not None:
            max_trials = int(p_tri.defaultValue())
    except Exception:
        pass
    return residual_thresh, max_trials


def huber_variance_fit(blue, green, heights, *, cancelled=lambda: False, progress=lambda done, total: None):
    from sklearn.linear_model import HuberRegressor, RANSACRegressor
    from sklearn.preprocessing import PolynomialFeatures

    if cancelled():
        raise InterruptedError("Point quality cancelled")
    b, g, y = (np.asarray(a, dtype=np.float64) for a in (blue, green, heights))
    if b.ndim != 1 or g.shape != b.shape or y.shape != b.shape:
        raise ValueError("Matching one-dimensional Blue/Green/height samples required")

    residual_thresh, max_trials = _phase02_defaults()
    n = len(y)
    keep = np.zeros(n, dtype=bool)
    reasons = np.full(n, "invalid_height", dtype="U40")
    ratio = np.full(n, np.nan)
    residual = np.full(n, np.nan)
    sigma = np.full(n, np.nan)
    inlier = np.zeros(n, dtype=bool)

    valid_y = np.isfinite(y) & (y != 0)
    reasons[valid_y] = "invalid_blue_green"
    valid = valid_y & np.isfinite(b) & np.isfinite(g) & (b > 0) & (g > 0)
    if not valid.any():
        raise ValueError("V8 point QC: no valid Blue/Green/height samples")

    scale = 10.0 / max(min(np.percentile(b[valid], 5), np.percentile(g[valid], 5)), 0.0001)
    ratio[valid] = np.log(np.maximum(b[valid] * scale, 1.1)) / np.log(np.maximum(g[valid] * scale, 1.1))
    reasons[valid] = "ratio_outside_open_0.1_5"
    candidates = valid & (ratio > 0.1) & (ratio < 5.0)
    if candidates.sum() < 20:
        raise ValueError("V8 point QC requires at least 20 valid ratio samples")

    X = ratio[candidates].reshape(-1, 1)
    target = y[candidates]
    poly = PolynomialFeatures(degree=2, include_bias=False)
    trend = RANSACRegressor(random_state=42, min_samples=0.1, max_trials=max_trials)
    trend.fit(poly.fit_transform(X), target)
    if cancelled():
        raise InterruptedError("Point quality cancelled")
    progress(1, 3)

    errors = target - trend.predict(poly.transform(X))
    clean = trend.inlier_mask_
    depth_features = poly.fit_transform(target[clean].reshape(-1, 1))
    variance = HuberRegressor(epsilon=1.35, max_iter=100)
    variance.fit(depth_features, errors[clean] ** 2)
    progress(2, 3)

    estimates = np.sqrt(np.maximum(variance.predict(poly.transform(target.reshape(-1, 1))), 0.0025))
    if not np.isfinite(errors).all() or not np.isfinite(estimates).all():
        raise ValueError("V8 point QC produced nonfinite residual/variance")
    if cancelled():
        raise InterruptedError("Point quality cancelled")

    residual[candidates] = errors
    sigma[candidates] = estimates
    inlier[candidates] = clean
    # Toolbox uses 0 as Auto, meaning the documented 3-sigma envelope for
    # Huber variance filtering. Zero is not a literal rejection multiplier.
    multiplier = residual_thresh if residual_thresh > 0 else 3.0
    keep[candidates] = np.abs(errors) <= multiplier * estimates
    reasons[candidates] = "outside_3sigma_envelope"
    reasons[keep] = "retained"
    progress(3, 3)
    return PointQuality(keep, reasons, ratio, residual, sigma, inlier, float(scale))
